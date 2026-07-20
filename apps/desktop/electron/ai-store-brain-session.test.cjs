const assert = require('node:assert/strict')
const { EventEmitter } = require('node:events')
const test = require('node:test')

const {
  AI_STORE_BRAIN_HOME_METRICS_MARKER,
  AI_STORE_BRAIN_HOME_RANGE_MARKER,
  AI_STORE_BRAIN_PARTITION,
  AI_STORE_BRAIN_READ_HOME_METRICS,
  AI_STORE_BRAIN_READ_SNAPSHOT,
  AI_STORE_BRAIN_OPEN_TITLE_EDITOR_MARKER,
  AI_STORE_BRAIN_PREPARE_TITLE_FORM_MARKER,
  AI_STORE_BRAIN_WRITE_TITLE_MARKER,
  assertStoreBrainRendererApiRequestAllowed,
  assertStoreBrainRendererApiResponseAllowed,
  contentFingerprint,
  createAiStoreBrainSessionManager,
  executeApprovedPlanById,
  executeAuthorizedPlan,
  isAllowedDouyinNavigation,
  openTitleEditorScript,
  parseCookieFile,
  prepareTitleFormScript,
  runScheduledExecutionOnce,
  syncAuthorizedSnapshotOnce,
  verifyPendingReviewOnce,
  writeTitleScript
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

test('Cookie parser accepts Netscape parent-domain notation for life.douyin.com', () => {
  const future = Math.floor(Date.now() / 1000) + 3_600
  const parsed = parseCookieFile(`.life.douyin.com\tTRUE\t/\tTRUE\t${future}\tlife_session\tsecret`)

  assert.equal(parsed.summary.acceptedCount, 1)
  assert.equal(parsed.summary.domainCount, 1)
  assert.equal(parsed.cookies[0].domain, '.life.douyin.com')
  assert.equal(parsed.cookies[0].url, 'https://life.douyin.com/')
  assert.equal(JSON.stringify(parsed.summary).includes('secret'), false)
})

test('Cookie parser rejects expired, malformed and out-of-scope files', () => {
  assert.throws(
    () =>
      parseCookieFile('[{"domain":"example.com","name":"session","value":"secret"}]', {
        nowMs: 1_700_000_000_000
      }),
    error => error?.code === 'COOKIE_SCOPE_INVALID'
  )
  assert.throws(
    () => parseCookieFile('{broken json'),
    error => error?.code === 'COOKIE_FILE_INVALID'
  )
})

test('navigation guard permits only HTTP Douyin-owned destinations', () => {
  assert.equal(isAllowedDouyinNavigation('https://life.douyin.com/p/login'), true)
  assert.equal(isAllowedDouyinNavigation('https://sso.douyin.com/login'), true)
  assert.equal(isAllowedDouyinNavigation('https://evil-douyin.com/'), false)
  assert.equal(isAllowedDouyinNavigation('file:///tmp/cookies.txt'), false)
  assert.equal(isAllowedDouyinNavigation('javascript:alert(1)'), false)
})

test('title adapter supports the current stable edit control and multi-step form', () => {
  const openScript = openTitleEditorScript('1867699113604123')
  const prepareScript = prepareTitleFormScript()
  const writeScript = writeTitleScript('【双人茶位】成都功夫茶双人套餐｜含果盘')
  const reviewScript = writeTitleScript('【双人茶位】成都功夫茶双人套餐｜含果盘', { submitForReview: true })

  assert.match(openScript, /productId \+ '_edit'/)
  assert.match(prepareScript, /确认已知悉/)
  assert.match(prepareScript, /下一步/)
  assert.match(writeScript, /TITLE_REVIEW_REQUIRED/)
  assert.ok(writeScript.indexOf('TITLE_REVIEW_REQUIRED') < writeScript.indexOf('setter.call'))
  assert.match(reviewScript, /submitForReview = true/)
  assert.ok(reviewScript.indexOf('setter.call') < reviewScript.indexOf('action.click'))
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
  const windowEvents = { closeCount: 0 }
  let snapshotReads = 0
  let titleWriteCalls = 0
  let titleWritten = false
  let transientCookieSetFailureUsed = false
  const targetSession = {
    clearStorageCallCount: 0,
    clearCache: async () => undefined,
    clearStorageData: async options => {
      targetSession.clearStorageCallCount += 1
      targetSession.cleared = options
    },
    cookies: {
      get: async () =>
        options.existingCookieCount ? Array.from({ length: options.existingCookieCount }, () => ({})) : [],
      remove: async (url, name) => removedCookies.push({ name, url }),
      set: async cookie => {
        if (
          options.failCookieSetOnceAfterClear &&
          targetSession.clearStorageCallCount > 0 &&
          !transientCookieSetFailureUsed
        ) {
          transientCookieSetFailureUsed = true
          throw new Error('transient cookie store rebuild')
        }
        storedCookies.push(cookie)
      }
    }
  }

  class FakeBrowserWindow extends EventEmitter {
    constructor(windowOptions) {
      super()
      this.options = windowOptions
      this.webContents = new EventEmitter()
      this.webContents.executeJavaScript = async script => {
        if (String(script).includes(AI_STORE_BRAIN_HOME_RANGE_MARKER)) {
          return { marker: AI_STORE_BRAIN_HOME_RANGE_MARKER, ok: true }
        }
        if (String(script).includes(AI_STORE_BRAIN_HOME_METRICS_MARKER)) {
          return (
            options.homeMetric || {
              adapterVersion: AI_STORE_BRAIN_HOME_METRICS_MARKER,
              capturedAt: '2026-07-20T00:00:01.000Z',
              grossMerchandiseValueChangeRate: 0.6038,
              grossMerchandiseValueFen: 83_780,
              orders: 11,
              ordersChangeRate: -0.2667,
              platformUpdatedLabel: '体验数据 16:23 更新',
              rangeLabel: '近7天',
              refundAmountChangeRate: 40.9681,
              refundAmountFen: 78_900,
              verifiedAmountChangeRate: -0.9193,
              verifiedAmountFen: 1_880,
              verifiedOrders: 1,
              verifiedOrdersChangeRate: -0.8333,
              visitors: null
            }
          )
        }
        if (String(script).includes(AI_STORE_BRAIN_OPEN_TITLE_EDITOR_MARKER)) {
          return options.openEditorResult || { marker: AI_STORE_BRAIN_OPEN_TITLE_EDITOR_MARKER, ok: true }
        }
        if (String(script).includes(AI_STORE_BRAIN_PREPARE_TITLE_FORM_MARKER)) {
          return (
            options.prepareTitleResult || {
              marker: AI_STORE_BRAIN_PREPARE_TITLE_FORM_MARKER,
              ok: true,
              ready: true
            }
          )
        }
        if (String(script).includes(AI_STORE_BRAIN_WRITE_TITLE_MARKER)) {
          options.onTitleWrite?.()
          const result = options.writeTitleResults?.[titleWriteCalls] ||
            options.writeTitleResult || { marker: AI_STORE_BRAIN_WRITE_TITLE_MARKER, ok: true }
          titleWriteCalls += 1
          titleWritten = result.ok === true
          return result
        }
        if (!String(script).includes('life-goods-dom-v1')) return probe
        snapshotReads += 1
        return snapshotReads <= (options.delayedSnapshotFailures || 0)
          ? { adapterVersion: 'life-goods-dom-v1', errorCode: 'NO_PRODUCT_ROWS' }
          : titleWritten && options.postWriteSnapshot
            ? options.postWriteSnapshot
            : readSnapshot
      }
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
      windowEvents.closeCount += 1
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
    sleep: async () => undefined,
    session: { fromPartition: partition => (assert.equal(partition, AI_STORE_BRAIN_PARTITION), targetSession) }
  })

  return { manager, removedCookies, storedCookies, targetSession, windowEvents }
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
  assert.equal(status.account.displayName, '测试门店')
  assert.equal(status.selectedStore.name, '测试门店')
  assert.equal(status.capabilities.canReadProducts, true)
  assert.equal(status.capabilities.canReadBusinessMetrics, false)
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
  assert.equal(removedCookies.length, 2)
})

test('system error page never counts as a connected merchant session', async () => {
  const { manager, removedCookies } = managerFixture({
    requiresLogin: false,
    riskControl: false,
    systemError: true,
    url: 'https://life.douyin.com/p/goods-list'
  })

  const preview = await manager.selectCookieFile()
  const status = await manager.commitCookieImport(preview.importId)

  assert.equal(status.state, 'error')
  assert.match(status.statusMessage, /系统错误/)
  assert.equal(removedCookies.length, 2)
})

test('disconnect clears all storage in only the dedicated partition', async () => {
  const { manager, targetSession } = managerFixture()

  const status = await manager.disconnect()

  assert.equal(status.state, 'disconnected')
  assert.equal(targetSession.clearStorageCallCount, 1)
  assert.equal(targetSession.cleared, undefined)
})

test('Cookie import can reconnect after the dedicated partition is disconnected', async () => {
  const { manager, storedCookies } = managerFixture(undefined, undefined, {
    failCookieSetOnceAfterClear: true
  })

  const disconnected = await manager.disconnect()
  const preview = await manager.selectCookieFile()
  const recovered = await manager.commitCookieImport(preview.importId)

  assert.equal(disconnected.state, 'disconnected')
  assert.equal(recovered.state, 'connected')
  assert.equal(storedCookies.length, 1)
})

test('Cookie recovery closes the stale verification window before rebuilding credentials', async () => {
  const { manager, windowEvents } = managerFixture()

  await manager.verify()
  const preview = await manager.selectCookieFile()
  const status = await manager.commitCookieImport(preview.importId)

  assert.equal(status.state, 'connected')
  assert.equal(windowEvents.closeCount, 1)
})

test('verification refuses a Douyin URL without account, store and authorized product data', async () => {
  const { manager, removedCookies } = managerFixture(undefined, {
    adapterVersion: 'life-goods-dom-v1',
    errorCode: 'NO_PRODUCT_ROWS'
  })

  const preview = await manager.selectCookieFile()
  const status = await manager.commitCookieImport(preview.importId)

  assert.equal(status.state, 'expired')
  assert.match(status.statusMessage, /账号、门店和授权商品数据/)
  assert.equal(removedCookies.length, 2)
})

test('status restores a persisted dedicated-partition login after app restart without returning Cookie data', async () => {
  const { manager } = managerFixture(undefined, undefined, { existingCookieCount: 1 })

  const status = await manager.status()

  assert.equal(status.state, 'connected')
  assert.equal(status.account.displayName, '测试门店')
  assert.equal(status.selectedStore.name, '测试门店')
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

test('read snapshot waits for the asynchronous product table and revalidates the session', async () => {
  const { manager } = managerFixture(undefined, undefined, { delayedSnapshotFailures: 2 })

  const snapshot = await manager.readSnapshot()

  assert.equal(snapshot.products[0].platformProductId, 'product-1')
})

test('read snapshot selects an allowlisted home range and returns only structured store metrics', async () => {
  const { manager } = managerFixture()
  const range = {
    from: '2026-07-13T00:00:00.000Z',
    timezone: 'Asia/Shanghai',
    to: '2026-07-20T00:00:00.000Z'
  }

  const snapshot = await manager.readSnapshot({ range })

  assert.equal(snapshot.businessMetricsStatus.state, 'available')
  assert.equal(snapshot.storeMetrics.length, 1)
  assert.equal(snapshot.storeMetrics[0].grossMerchandiseValueFen, 83_780)
  assert.equal(snapshot.storeMetrics[0].refundAmountFen, 78_900)
  assert.equal(snapshot.storeMetrics[0].sourceRangeLabel, 'last_7_days')
  assert.deepEqual(snapshot.storeMetrics[0].range, range)
  assert.equal(JSON.stringify(snapshot).includes('体验数据 16:23 更新'), true)
  assert.equal(AI_STORE_BRAIN_READ_HOME_METRICS.includes('localStorage'), false)
  assert.equal(AI_STORE_BRAIN_READ_HOME_METRICS.includes('document.cookie'), false)
  assert.equal(AI_STORE_BRAIN_READ_HOME_METRICS.includes('innerHTML'), false)
})

test('read snapshot rejects non-China or overlong business ranges before navigation', async () => {
  const { manager } = managerFixture()

  await assert.rejects(
    manager.readSnapshot({
      range: {
        from: '2026-06-01T00:00:00.000Z',
        timezone: 'UTC',
        to: '2026-07-20T00:00:00.000Z'
      }
    }),
    error => error?.code === 'INVALID_REQUEST'
  )
})

test('approved title execution checks baseline, uses a one-time grant and re-reads the platform result', async () => {
  const beforeContent = {
    benefits: [],
    coverImageUrl: null,
    description: '下午茶',
    priceFen: 8800,
    tags: [],
    title: '双人下午茶'
  }
  const afterContent = { ...beforeContent, title: '杭州双人功夫茶体验' }
  const afterSnapshot = {
    account: { displayName: '测试门店', id: 'account-1', maskedIdentity: null },
    capturedAt: '2026-07-20T00:01:00.000Z',
    metrics: [],
    products: [
      {
        content: afterContent,
        platformDisplayedSales: 32,
        platformProductId: 'product-1',
        status: 'active',
        storeId: 'store-1'
      }
    ],
    selectedStoreId: 'store-1',
    stores: [{ accountId: 'account-1', city: null, id: 'store-1', name: '测试门店', status: 'active' }]
  }
  const { manager } = managerFixture(undefined, undefined, { postWriteSnapshot: afterSnapshot })
  const authorization = {
    approvalId: 'approval_1',
    baseline: { content: beforeContent, fingerprint: contentFingerprint(beforeContent), productId: 'product-local-1' },
    changes: [
      {
        field: 'title',
        proposedValue: afterContent.title,
        rationale: '测试低风险单字段写入',
        sourceEvidenceIds: []
      }
    ],
    executionId: 'execution_1',
    expiresAt: new Date(1_700_000_000_000 + 5 * 60 * 1000).toISOString(),
    idempotencyKey: 'b'.repeat(64),
    platformProductId: 'product-1',
    token: 'a'.repeat(48)
  }

  const order = []
  const result = await executeAuthorizedPlan(manager, authorization, {
    authorize: async sanitized => {
      order.push('authorize')
      assert.equal(sanitized.executionId, authorization.executionId)
    },
    verify: async (_sanitized, verifiedResult) => {
      order.push('verify')
      assert.equal(verifiedResult.postWriteContent.title, afterContent.title)
    }
  })

  assert.equal(result.fieldResults[0].status, 'succeeded')
  assert.equal(result.postWriteContent.title, afterContent.title)
  assert.deepEqual(order, ['authorize', 'verify'])
  await assert.rejects(
    manager.executeApprovedPlan(authorization, async () => undefined),
    error => error?.code === 'APPROVAL_REQUIRED'
  )
})

test('main-owned execution prepares and consumes the grant without returning it to the renderer', async () => {
  const authorization = {
    approvalId: 'approval_main_1',
    baseline: {
      content: {
        benefits: [],
        coverImageUrl: null,
        description: '下午茶',
        priceFen: 8800,
        tags: [],
        title: '双人下午茶'
      },
      fingerprint: 'unused-by-mock',
      productId: 'product-local-1'
    },
    changes: [{ field: 'title', proposedValue: '杭州双人功夫茶体验' }],
    executionId: 'execution_main_1',
    expiresAt: '2026-07-20T00:05:00Z',
    idempotencyKey: 'a'.repeat(64),
    platformProductId: 'platform-1',
    token: 'main-process-secret-grant'.padEnd(48, 'x')
  }
  const platformResult = {
    baselineFingerprint: 'fingerprint-1',
    executionId: authorization.executionId,
    fieldResults: [{ errorCode: null, field: 'title', status: 'succeeded', verifiedAt: '2026-07-20T00:00:00Z' }],
    idempotencyKey: authorization.idempotencyKey,
    postWriteContent: null,
    preWriteContent: authorization.baseline.content
  }
  const execution = {
    approvalId: authorization.approvalId,
    baselineFingerprint: 'fingerprint-1',
    completedAt: '2026-07-20T00:00:00Z',
    createdAt: '2026-07-20T00:00:00Z',
    fieldResults: platformResult.fieldResults,
    id: authorization.executionId,
    planId: 'plan-main-1',
    rollbackOfExecutionId: null,
    status: 'succeeded'
  }
  const order = []
  const manager = {
    executeApprovedPlan: async (grant, consume) => {
      await consume(grant)
      return platformResult
    }
  }

  const returned = await executeApprovedPlanById(manager, execution.planId, {
    authorize: async grant => {
      order.push('authorize')
      assert.equal(grant.token, authorization.token)
    },
    get: async executionId => {
      order.push('get')
      assert.equal(executionId, execution.id)
      return execution
    },
    prepare: async planId => {
      order.push('prepare')
      assert.equal(planId, execution.planId)
      return { ...execution, authorization, completedAt: null, status: 'queued' }
    },
    verify: async (grant, result) => {
      order.push('verify')
      assert.equal(grant.token, authorization.token)
      assert.equal(result.executionId, execution.id)
    }
  })

  assert.deepEqual(order, ['prepare', 'authorize', 'verify', 'get'])
  assert.deepEqual(returned, execution)
  assert.equal(JSON.stringify(returned).includes(authorization.token), false)
})

test('main-owned sync reads and ingests the allowlisted snapshot without exposing it to the renderer', async () => {
  const range = {
    from: '2026-07-13T00:00:00Z',
    timezone: 'Asia/Shanghai',
    to: '2026-07-20T00:00:00Z'
  }
  const snapshot = {
    account: { displayName: '测试门店', id: 'account-1', maskedIdentity: null },
    capturedAt: '2026-07-20T00:00:00Z',
    metrics: [],
    products: [{ platformProductId: 'platform-1', storeId: 'store-1' }],
    selectedStoreId: 'store-1',
    stores: [{ id: 'store-1', name: '测试门店' }]
  }
  const created = { id: 'sync-main-1', status: 'queued', storeId: snapshot.selectedStoreId }
  const completed = {
    completedAt: '2026-07-20T00:00:01Z',
    id: created.id,
    resources: [],
    status: 'succeeded',
    storeId: snapshot.selectedStoreId
  }
  const order = []
  const manager = {
    readSnapshot: async input => {
      order.push('read')
      assert.deepEqual(input, { range })
      return snapshot
    }
  }

  const returned = await syncAuthorizedSnapshotOnce(
    manager,
    { expectedStoreId: snapshot.selectedStoreId, range },
    {
      ingest: async (syncRunId, ingested) => {
        order.push('ingest')
        assert.equal(syncRunId, created.id)
        assert.equal(ingested, snapshot)
        return completed
      },
      start: async input => {
        order.push('start')
        assert.deepEqual(input, {
          range,
          resources: ['account', 'stores', 'products', 'business_metrics'],
          storeId: snapshot.selectedStoreId
        })
        return created
      }
    }
  )

  assert.deepEqual(order, ['read', 'start', 'ingest'])
  assert.deepEqual(returned, completed)
  assert.equal(JSON.stringify(returned).includes('platform-1'), false)
  await assert.rejects(
    () =>
      syncAuthorizedSnapshotOnce(manager, { expectedStoreId: 'store-2', range }, {
        ingest: async () => completed,
        start: async () => created
      }),
    error => error?.code === 'BASELINE_CONFLICT'
  )
})

test('renderer API cannot create syncs, bypass main-owned execution or receive an execution grant', () => {
  const blocked = [
    { method: 'POST', path: '/api/plugins/ai-store-brain/executions' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/approvals/approval-1/schedule' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/sync-runs' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/sync-runs/sync-1/ingest' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/executions/execution-1/authorize' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/executions/execution-1/verify' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/executions/execution-1/manual-verify' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/executions/execution-1/review-verify' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/scheduled-executions/claim' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/scheduled-executions/scheduled-1/complete' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/public/../executions' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/public/%2e%2e/executions' },
    { method: 'POST', path: '/api/plugins/ai-store-brain/%65xecutions' },
    { method: 'POST', path: '/api/plugins/ai-store-brain//executions?source=renderer' },
    { method: 'POST', path: '//api/plugins/ai-store-brain/executions' },
    { method: 'POST', path: '/api/plugins/ai-store-brain%2fexecutions' },
    { method: 'POST', path: '/api/plugins/ai-store-brain\\executions' },
    { method: ' post ', path: '/api/plugins/ai-store-brain/executions/' },
    {
      body: { authorizationToken: 'x'.repeat(48) },
      method: 'POST',
      path: '/api/plugins/ai-store-brain/other'
    }
  ]
  for (const request of blocked) {
    assert.throws(
      () => assertStoreBrainRendererApiRequestAllowed(request),
      error => error?.code === 'APPROVAL_REQUIRED'
    )
  }

  assert.equal(
    assertStoreBrainRendererApiRequestAllowed({
      method: 'GET',
      path: '/api/plugins/ai-store-brain/executions/execution-1'
    }),
    true
  )
  assert.equal(
    assertStoreBrainRendererApiRequestAllowed({
      method: 'POST',
      path: '/api/plugins/ai-store-brain/executions/execution-1/rollback'
    }),
    true
  )
  assert.throws(
    () =>
      assertStoreBrainRendererApiResponseAllowed(
        { method: 'GET', path: '/api/plugins/ai-store-brain/health' },
        { authorization: { token: 'x'.repeat(48) } }
      ),
    error => error?.code === 'APPROVAL_REQUIRED'
  )
})

test('title execution refuses to click without backend authorization and authorizes before the write', async () => {
  const events = []
  const { manager } = managerFixture(undefined, undefined, {
    onTitleWrite: () => events.push('write')
  })
  const content = {
    benefits: [],
    coverImageUrl: null,
    description: '下午茶',
    priceFen: 8800,
    tags: [],
    title: '双人下午茶'
  }
  const authorization = {
    approvalId: 'approval_3',
    baseline: { content, fingerprint: contentFingerprint(content), productId: 'product-local-1' },
    changes: [{ field: 'title', proposedValue: '杭州双人茶', rationale: '测试', sourceEvidenceIds: [] }],
    executionId: 'execution_3',
    expiresAt: new Date(1_700_000_000_000 + 5 * 60 * 1000).toISOString(),
    idempotencyKey: 'e'.repeat(64),
    platformProductId: 'product-1',
    token: 'f'.repeat(48)
  }

  await assert.rejects(manager.executeApprovedPlan(authorization), error => error?.code === 'APPROVAL_REQUIRED')
  assert.deepEqual(events, [])

  await manager.executeApprovedPlan(authorization, async () => events.push('authorize'))
  assert.deepEqual(events.slice(0, 2), ['authorize', 'write'])
})

test('title execution fails closed when the registered page action drifts', async () => {
  const beforeContent = {
    benefits: [],
    coverImageUrl: null,
    description: '下午茶',
    priceFen: 8800,
    tags: [],
    title: '双人下午茶'
  }
  const { manager } = managerFixture(undefined, undefined, {
    openEditorResult: { marker: AI_STORE_BRAIN_OPEN_TITLE_EDITOR_MARKER, ok: false, reason: 'EDIT_ACTION_NOT_UNIQUE' }
  })
  const result = await manager.executeApprovedPlan(
    {
      approvalId: 'approval_2',
      baseline: {
        content: beforeContent,
        fingerprint: contentFingerprint(beforeContent),
        productId: 'product-local-1'
      },
      changes: [{ field: 'title', proposedValue: '杭州双人茶', rationale: '测试', sourceEvidenceIds: [] }],
      executionId: 'execution_2',
      expiresAt: new Date(1_700_000_000_000 + 5 * 60 * 1000).toISOString(),
      idempotencyKey: 'c'.repeat(64),
      platformProductId: 'product-1',
      token: 'd'.repeat(48)
    },
    async () => undefined
  )

  assert.equal(result.fieldResults[0].status, 'failed')
  assert.equal(result.fieldResults[0].errorCode, 'PLATFORM_PAGE_CHANGED')
  assert.equal(result.postWriteContent, null)
})

test('title execution reports platform review without clicking a direct-save action', async () => {
  const beforeContent = {
    benefits: [],
    coverImageUrl: null,
    description: '下午茶',
    priceFen: 8800,
    tags: [],
    title: '双人下午茶'
  }
  const { manager } = managerFixture(undefined, undefined, {
    writeTitleResult: {
      marker: AI_STORE_BRAIN_WRITE_TITLE_MARKER,
      ok: false,
      reason: 'TITLE_REVIEW_REQUIRED'
    }
  })
  const result = await manager.executeApprovedPlan(
    {
      approvalId: 'approval_review_1',
      baseline: {
        content: beforeContent,
        fingerprint: contentFingerprint(beforeContent),
        productId: 'product-local-1'
      },
      changes: [
        {
          field: 'title',
          proposedValue: '【双人茶位】成都功夫茶双人套餐｜含果盘',
          rationale: '真实页面审核门禁测试',
          sourceEvidenceIds: []
        }
      ],
      executionId: 'execution_review_1',
      expiresAt: new Date(1_700_000_000_000 + 5 * 60 * 1000).toISOString(),
      idempotencyKey: '1'.repeat(64),
      platformProductId: 'product-1',
      token: '2'.repeat(48)
    },
    async () => undefined
  )

  assert.equal(result.fieldResults[0].status, 'failed')
  assert.equal(result.fieldResults[0].errorCode, 'PLATFORM_REVIEW_REQUIRED')
  assert.equal(result.postWriteContent, null)
})

test('title execution submits async review only after a second explicit confirmation', async () => {
  const beforeContent = {
    benefits: [],
    coverImageUrl: null,
    description: '下午茶',
    priceFen: 8800,
    tags: [],
    title: '双人下午茶'
  }
  const confirmations = []
  const { manager } = managerFixture(undefined, undefined, {
    writeTitleResults: [
      {
        marker: AI_STORE_BRAIN_WRITE_TITLE_MARKER,
        ok: false,
        reason: 'TITLE_REVIEW_REQUIRED'
      },
      {
        marker: AI_STORE_BRAIN_WRITE_TITLE_MARKER,
        ok: true,
        reviewSubmitted: true
      }
    ]
  })
  const result = await manager.executeApprovedPlan(
    {
      approvalId: 'approval_review_2',
      baseline: {
        content: beforeContent,
        fingerprint: contentFingerprint(beforeContent),
        productId: 'product-local-1'
      },
      changes: [
        {
          field: 'title',
          proposedValue: '【双人茶位】成都功夫茶双人套餐｜含果盘',
          rationale: '真实页面审核门禁测试',
          sourceEvidenceIds: []
        }
      ],
      executionId: 'execution_review_2',
      expiresAt: new Date(1_700_000_000_000 + 5 * 60 * 1000).toISOString(),
      idempotencyKey: '3'.repeat(64),
      platformProductId: 'product-1',
      token: '4'.repeat(48)
    },
    async () => undefined,
    {
      confirmReviewSubmission: async details => {
        confirmations.push(details)
        return true
      }
    }
  )

  assert.equal(confirmations.length, 1)
  assert.equal(confirmations[0].baselineTitle, '双人下午茶')
  assert.equal(confirmations[0].proposedTitle, '【双人茶位】成都功夫茶双人套餐｜含果盘')
  assert.equal(result.fieldResults[0].status, 'pending_review')
  assert.equal(result.fieldResults[0].errorCode, null)
  assert.equal(result.postWriteContent, null)
})

test('pending platform review verification forwards only the freshly read allowlisted product', async () => {
  const content = {
    benefits: [],
    coverImageUrl: null,
    description: '下午茶',
    priceFen: 8800,
    tags: [],
    title: '审核后的标题'
  }
  const payloads = []
  const result = await verifyPendingReviewOnce(
    {
      readSnapshot: async () => ({ products: [{ content, platformProductId: 'product-1' }] }),
      verify: async () => ({ state: 'connected' })
    },
    { executionId: 'execution_review_3', platformProductId: 'product-1' },
    async payload => {
      payloads.push(payload)
      return { id: payload.executionId, status: 'succeeded' }
    }
  )

  assert.equal(result.status, 'succeeded')
  assert.deepEqual(payloads, [{ content, executionId: 'execution_review_3', platformProductId: 'product-1' }])
})

test('scheduled runner consumes one leased grant, verifies it and completes the schedule', async () => {
  const events = []
  const authorization = {
    approvalId: 'approval-scheduled-1',
    baseline: {
      content: {
        benefits: [],
        coverImageUrl: null,
        description: '下午茶',
        priceFen: 8800,
        tags: [],
        title: '双人下午茶'
      },
      fingerprint: 'a'.repeat(64),
      productId: 'product-1'
    },
    changes: [{ field: 'title', proposedValue: '杭州双人茶', rationale: '测试', sourceEvidenceIds: [] }],
    executionId: 'execution-scheduled-1',
    expiresAt: '2030-01-01T00:00:00Z',
    idempotencyKey: 'b'.repeat(64),
    platformProductId: 'platform-1',
    token: 'c'.repeat(48)
  }
  const manager = {
    executeApprovedPlan: async (grant, consume) => {
      await consume(grant)
      return {
        baselineFingerprint: grant.baseline.fingerprint,
        executionId: grant.executionId,
        fieldResults: [{ errorCode: null, field: 'title', status: 'succeeded', verifiedAt: '2026-07-20T00:00:00Z' }],
        idempotencyKey: grant.idempotencyKey,
        postWriteContent: { ...grant.baseline.content, title: '杭州双人茶' },
        preWriteContent: grant.baseline.content
      }
    }
  }
  const result = await runScheduledExecutionOnce(manager, {
    authorize: async () => events.push('authorize'),
    claim: async () => ({
      item: { id: 'scheduled-1', status: 'executing' },
      nextDueAt: null,
      preparedExecution: { authorization, id: authorization.executionId }
    }),
    complete: async (_id, payload) => {
      events.push(`complete:${payload.succeeded}`)
      return { item: { id: 'scheduled-1', status: 'succeeded' }, nextDueAt: null }
    },
    verify: async () => events.push('verify')
  })

  assert.equal(result.item.status, 'succeeded')
  assert.equal(result.processed, true)
  assert.deepEqual(events, ['authorize', 'verify', 'complete:true'])
})

test('scheduled runner records a terminal failure instead of automatically retrying', async () => {
  const completions = []
  const result = await runScheduledExecutionOnce(
    {
      executeApprovedPlan: async () => {
        const error = new Error('登录失效')
        error.code = 'SESSION_EXPIRED'
        throw error
      }
    },
    {
      authorize: async () => undefined,
      claim: async () => ({
        item: { id: 'scheduled-2', status: 'executing' },
        nextDueAt: null,
        preparedExecution: {
          authorization: { executionId: 'execution-2' },
          id: 'execution-2'
        }
      }),
      complete: async (_id, payload) => {
        completions.push(payload)
        return { item: { id: 'scheduled-2', status: 'failed' }, nextDueAt: null }
      },
      verify: async () => undefined
    }
  )

  assert.equal(result.item.status, 'failed')
  assert.deepEqual(completions, [{ errorCode: 'SESSION_EXPIRED', executionId: 'execution-2', succeeded: false }])
})

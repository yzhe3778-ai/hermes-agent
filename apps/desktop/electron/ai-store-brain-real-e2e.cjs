#!/usr/bin/env electron

const fs = require('node:fs')
const path = require('node:path')

const { app, BrowserWindow, session } = require('electron')

const { createAiStoreBrainSessionManager } = require('./ai-store-brain-session.cjs')
const { installSessionPermissionPolicy } = require('./browser-session-policy.cjs')

let e2eResultFile = null
const keepAlive = setInterval(() => undefined, 1_000)
app.on('window-all-closed', () => undefined)

function argument(name) {
  const index = process.argv.indexOf(name)
  return index >= 0 ? process.argv[index + 1] : null
}

function requiredAbsolutePath(name) {
  const value = argument(name)
  if (!value || !path.isAbsolute(value)) {
    throw new Error(`${name} 必须是绝对路径。`)
  }
  return path.resolve(value)
}

function optionalAbsolutePath(name) {
  const value = argument(name)
  if (!value) return null
  if (!path.isAbsolute(value)) throw new Error(`${name} 必须是绝对路径。`)
  return path.resolve(value)
}

function latestCompletedChinaDaysRange(days = 7, now = new Date()) {
  const offsetMs = 8 * 60 * 60 * 1_000
  const dayMs = 24 * 60 * 60 * 1_000
  const chinaNow = new Date(now.getTime() + offsetMs)
  const toMs = Date.UTC(chinaNow.getUTCFullYear(), chinaNow.getUTCMonth(), chinaNow.getUTCDate()) - offsetMs
  return {
    from: new Date(toMs - days * dayMs).toISOString(),
    timezone: 'Asia/Shanghai',
    to: new Date(toMs).toISOString()
  }
}

function safeResult(preview, status, snapshot) {
  return {
    accountLabel: snapshot.account.displayName,
    adapterVersion: 'life-goods-dom-v1',
    cookieImport: {
      acceptedCount: preview.acceptedCount,
      domainCount: preview.domainCount,
      earliestExpiryAt: preview.earliestExpiryAt,
      rejectedCount: preview.rejectedCount,
      sourceFormat: preview.sourceFormat
    },
    businessMetricsState: snapshot.businessMetricsStatus?.state ?? 'not_requested',
    metricsCount: snapshot.metrics.length,
    productCount: snapshot.products.length,
    sessionState: status.state,
    storeMetricsCount: snapshot.storeMetrics?.length ?? 0,
    storeLabel: snapshot.stores.find(store => store.id === snapshot.selectedStoreId)?.name ?? null
  }
}

async function main() {
  const cookieFile = requiredAbsolutePath('--cookie-file')
  const resultFile = requiredAbsolutePath('--result-file')
  const snapshotFile = optionalAbsolutePath('--snapshot-file')
  e2eResultFile = resultFile
  const userDataDir = requiredAbsolutePath('--store-brain-user-data')
  if (!fs.statSync(cookieFile).isFile()) throw new Error('Cookie 文件不存在。')
  fs.writeFileSync(resultFile, `${JSON.stringify({ status: 'started' })}\n`, { mode: 0o600 })
  fs.mkdirSync(userDataDir, { recursive: true })
  app.setPath('userData', userDataDir)

  await app.whenReady()
  const manager = createAiStoreBrainSessionManager({
    BrowserWindow,
    dialog: {
      showOpenDialog: async () => ({ canceled: false, filePaths: [cookieFile] })
    },
    installSessionPermissionPolicy,
    session
  })

  try {
    const preview = await manager.selectCookieFile()
    if (!preview) throw new Error('Cookie 文件未选择。')
    const status = await manager.commitCookieImport(preview.importId)
    if (status.state !== 'connected') throw new Error(status.statusMessage)
    const snapshot = await manager.readSnapshot({
      range: latestCompletedChinaDaysRange()
    })
    if (snapshotFile) {
      fs.writeFileSync(snapshotFile, `${JSON.stringify(snapshot)}\n`, { mode: 0o600 })
    }
    const result = safeResult(preview, status, snapshot)
    fs.writeFileSync(resultFile, `${JSON.stringify(result, null, 2)}\n`, { mode: 0o600 })
    process.stdout.write(`${JSON.stringify(result)}\n`)
  } finally {
    await manager.disconnect().catch(() => undefined)
  }
}

main()
  .then(() => {
    clearInterval(keepAlive)
    app.quit()
  })
  .catch(error => {
    clearInterval(keepAlive)
    const code = typeof error?.code === 'string' ? error.code : 'E2E_FAILED'
    const message = error instanceof Error ? error.message : '真实隔离验收失败。'
    if (e2eResultFile) {
      fs.writeFileSync(e2eResultFile, `${JSON.stringify({ code, message, status: 'failed' }, null, 2)}\n`, {
        mode: 0o600
      })
    }
    process.stderr.write(`${JSON.stringify({ code, message })}\n`)
    app.exit(1)
  })

#!/usr/bin/env electron

const fs = require('node:fs')
const path = require('node:path')

const { app, BrowserWindow, session } = require('electron')

const { createAiStoreBrainSessionManager } = require('./ai-store-brain-session.cjs')
const { installSessionPermissionPolicy } = require('./browser-session-policy.cjs')

let e2eResultFile = null
let e2ePhase = 'startup'
const keepAlive = setInterval(() => undefined, 1_000)
app.on('window-all-closed', () => undefined)

function argument(name) {
  const index = process.argv.indexOf(name)
  return index >= 0 ? process.argv[index + 1] : null
}

function hasArgument(name) {
  return process.argv.includes(name)
}

function markPhase(phase) {
  e2ePhase = phase
  if (e2eResultFile) {
    fs.writeFileSync(e2eResultFile, `${JSON.stringify({ phase, status: 'running' })}\n`, { mode: 0o600 })
  }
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
    markPhase('initial_cookie_import')
    const preview = await manager.selectCookieFile()
    if (!preview) throw new Error('Cookie 文件未选择。')
    const status = await manager.commitCookieImport(preview.importId)
    if (status.state !== 'connected') throw new Error(status.statusMessage)
    markPhase('initial_snapshot')
    const snapshot = await manager.readSnapshot({
      range: latestCompletedChinaDaysRange()
    })
    if (snapshotFile) {
      fs.writeFileSync(snapshotFile, `${JSON.stringify(snapshot)}\n`, { mode: 0o600 })
    }
    const result = safeResult(preview, status, snapshot)
    if (hasArgument('--exercise-recovery')) {
      markPhase('invalidate_session')
      const disconnectedStatus = await manager.disconnect()
      if (disconnectedStatus.state !== 'disconnected') {
        throw new Error(`清除隔离凭证后应进入 disconnected，实际为 ${disconnectedStatus.state}。`)
      }

      markPhase('verify_expired')
      const expiredStatus = await manager.verify()
      if (expiredStatus.state !== 'expired') {
        throw new Error(`清除隔离凭证后应进入 expired，实际为 ${expiredStatus.state}。`)
      }

      markPhase('recovery_cookie_import')
      const recoveryPreview = await manager.selectCookieFile()
      if (!recoveryPreview) throw new Error('恢复阶段未选择 Cookie 文件。')
      const recoveredStatus = await manager.commitCookieImport(recoveryPreview.importId)
      if (recoveredStatus.state !== 'connected') throw new Error(recoveredStatus.statusMessage)
      markPhase('recovered_snapshot')
      const recoveredSnapshot = await manager.readSnapshot()
      result.recovery = {
        expiredState: expiredStatus.state,
        productCount: recoveredSnapshot.products.length,
        recoveredState: recoveredStatus.state
      }
    }
    e2ePhase = 'complete'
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
      fs.writeFileSync(
        e2eResultFile,
        `${JSON.stringify({ code, message, phase: e2ePhase, status: 'failed' }, null, 2)}\n`,
        { mode: 0o600 }
      )
    }
    process.stderr.write(`${JSON.stringify({ code, message })}\n`)
    app.exit(1)
  })

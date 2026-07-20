const { hardenWebviewAttachment, isAllowedGuestNavigationUrl, isHermesBrowserPartition } = require('./hardening.cjs')

const GMAIL_SHARED_PARTITION = 'persist:hermes-browser-gmail'
const GMAIL_SHARED_HOSTS = new Set(['accounts.google.com', 'mail.google.com'])

function browserPartitionBoundaryTarget(partition, url) {
  if (!isHermesBrowserPartition(partition) || typeof url !== 'string') {
    return null
  }

  let parsed
  try {
    parsed = new URL(url)
  } catch {
    return null
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return null
  }

  const host = parsed.hostname.toLowerCase()
  if (partition === GMAIL_SHARED_PARTITION) {
    return GMAIL_SHARED_HOSTS.has(host) ? null : parsed.href
  }

  return host === 'mail.google.com' ? parsed.href : null
}

function isAudioCapturePermission(permission, details) {
  if (permission === 'audioCapture') {
    return true
  }
  if (permission !== 'media') {
    return false
  }

  const mediaTypes = details?.mediaTypes
  if (!Array.isArray(mediaTypes) || mediaTypes.length === 0) {
    return true
  }

  return mediaTypes.includes('audio') && !mediaTypes.includes('video')
}

function createSessionPermissionPolicyInstaller() {
  const configuredSessions = new WeakSet()

  return function install(targetSession, options = {}) {
    if (!targetSession || (typeof targetSession !== 'object' && typeof targetSession !== 'function')) {
      throw new TypeError('Electron session is required')
    }
    if (configuredSessions.has(targetSession)) {
      return false
    }

    configuredSessions.add(targetSession)
    const allowAudioCapture = options.allowAudioCapture === true

    targetSession.setPermissionRequestHandler?.((_webContents, permission, callback, details) => {
      callback(allowAudioCapture && isAudioCapturePermission(permission, details))
    })

    targetSession.setPermissionCheckHandler?.((_webContents, permission, _origin, details) => {
      if (!allowAudioCapture || (permission !== 'media' && permission !== 'audioCapture')) {
        return false
      }

      return details?.mediaType !== 'video'
    })

    targetSession.setDevicePermissionHandler?.(() => false)
    targetSession.setDisplayMediaRequestHandler?.((_request, callback) => callback({}))
    try {
      targetSession.setBluetoothPairingHandler?.((_details, callback) => callback({ confirmed: false }))
    } catch {
      // macOS owns Bluetooth pairing UI. Device selection is still denied on
      // the guest WebContents before a pairing request can be created.
    }

    if (options.blockDownloads === true) {
      targetSession.on?.('will-download', (event, item) => {
        event.preventDefault?.()
        item?.cancel?.()
      })
    }

    return true
  }
}

const installSessionPermissionPolicy = createSessionPermissionPolicyInstaller()
const configuredGuests = new WeakSet()
const configuredApps = new WeakSet()

function cancelSelection(event, callback, value) {
  event?.preventDefault?.()
  callback?.(value)
}

function hardenAttachedGuestWebContents(guest, partition) {
  if (!guest || configuredGuests.has(guest)) {
    return false
  }

  configuredGuests.add(guest)
  guest.setWindowOpenHandler?.(() => ({ action: 'deny' }))

  const guardNavigation = (event, url, _isInPlace, isMainFrame) => {
    const targetUrl = event?.url || url

    if (!isAllowedGuestNavigationUrl(targetUrl, partition)) {
      event?.preventDefault?.()
      return
    }

    if ((event?.isMainFrame ?? isMainFrame) === false) {
      return
    }

    const boundaryTarget = browserPartitionBoundaryTarget(partition, targetUrl)
    if (boundaryTarget) {
      event?.preventDefault?.()
      guest.hostWebContents?.send?.('hermes:browser:drive', { action: 'navigate', url: boundaryTarget })
    }
  }

  guest.on?.('will-navigate', guardNavigation)
  guest.on?.('will-redirect', guardNavigation)
  guest.on?.('will-attach-webview', event => event?.preventDefault?.())
  guest.on?.('select-bluetooth-device', (event, _devices, callback) => cancelSelection(event, callback, ''))
  guest.on?.('select-hid-device', (event, _details, callback) => cancelSelection(event, callback, undefined))
  guest.on?.('select-serial-port', (event, _ports, _webContents, callback) => cancelSelection(event, callback, ''))
  guest.on?.('select-usb-device', (event, _details, callback) => cancelSelection(event, callback, undefined))

  return true
}

function installHermesGuestHardening({ app, electronSession }) {
  if (!app?.on || !electronSession?.fromPartition) {
    throw new TypeError('Electron app and session modules are required')
  }
  if (configuredApps.has(app)) {
    return false
  }

  configuredApps.add(app)
  const configuredHosts = new WeakSet()

  app.on('web-contents-created', (_event, host) => {
    if (!host?.on || configuredHosts.has(host)) {
      return
    }

    configuredHosts.add(host)
    const pendingPartitions = []

    host.on('will-attach-webview', (event, webPreferences, params) => {
      const result = hardenWebviewAttachment(event, webPreferences, params)
      if (!result.allowed) {
        return
      }

      try {
        const targetSession = electronSession.fromPartition(result.partition)
        installSessionPermissionPolicy(targetSession, { blockDownloads: true })
        pendingPartitions.push(result.partition)
      } catch {
        event?.preventDefault?.()
      }
    })

    host.on('did-attach-webview', (_event, guest) => {
      const partition = pendingPartitions.shift()
      if (!partition) {
        guest?.destroy?.()
        return
      }

      hardenAttachedGuestWebContents(guest, partition)
    })
  })

  return true
}

module.exports = {
  createSessionPermissionPolicyInstaller,
  hardenAttachedGuestWebContents,
  installHermesGuestHardening,
  installSessionPermissionPolicy,
  isAudioCapturePermission
}

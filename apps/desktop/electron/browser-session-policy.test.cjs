const assert = require('node:assert/strict')
const { EventEmitter } = require('node:events')
const test = require('node:test')

const {
  createSessionPermissionPolicyInstaller,
  hardenAttachedGuestWebContents,
  installHermesGuestHardening,
  installSessionPermissionPolicy
} = require('./browser-session-policy.cjs')

function fakeSession() {
  const handlers = {}
  const calls = new Map()
  const target = new EventEmitter()

  for (const method of [
    'setBluetoothPairingHandler',
    'setDevicePermissionHandler',
    'setDisplayMediaRequestHandler',
    'setPermissionCheckHandler',
    'setPermissionRequestHandler'
  ]) {
    target[method] = handler => {
      handlers[method] = handler
      calls.set(method, (calls.get(method) || 0) + 1)
    }
  }

  return { calls, handlers, target }
}

function requestPermission(handler, permission, details = {}) {
  let granted = null
  handler(
    {},
    permission,
    value => {
      granted = value
    },
    details
  )
  return granted
}

test('persistent Hermes browser sessions deny website and device permissions by default', () => {
  const { handlers, target } = fakeSession()

  assert.equal(installSessionPermissionPolicy(target, { blockDownloads: true }), true)

  const requestCases = [
    ['media', { mediaTypes: ['audio'] }],
    ['media', { mediaTypes: ['video'] }],
    ['geolocation', {}],
    ['notifications', {}],
    ['clipboard-read', {}],
    ['display-capture', {}],
    ['midi', {}],
    ['midiSysex', {}],
    ['idle-detection', {}]
  ]

  for (const [permission, details] of requestCases) {
    assert.equal(requestPermission(handlers.setPermissionRequestHandler, permission, details), false, permission)
  }

  for (const permission of [
    'media',
    'geolocation',
    'notifications',
    'clipboard-read',
    'hid',
    'usb',
    'serial',
    'midi',
    'idle-detection'
  ]) {
    assert.equal(handlers.setPermissionCheckHandler({}, permission, 'https://www.douyin.com', {}), false, permission)
  }

  assert.equal(handlers.setDevicePermissionHandler({ deviceType: 'hid' }), false)
  assert.equal(handlers.setDevicePermissionHandler({ deviceType: 'serial' }), false)
  assert.equal(handlers.setDevicePermissionHandler({ deviceType: 'usb' }), false)

  let streams = null
  handlers.setDisplayMediaRequestHandler({}, value => {
    streams = value
  })
  assert.deepEqual(streams, {})

  let pairing = null
  handlers.setBluetoothPairingHandler({}, value => {
    pairing = value
  })
  assert.deepEqual(pairing, { confirmed: false })

  let downloadPrevented = false
  let downloadCancelled = false
  target.emit(
    'will-download',
    { preventDefault: () => (downloadPrevented = true) },
    { cancel: () => (downloadCancelled = true) },
    {}
  )
  assert.equal(downloadPrevented, true)
  assert.equal(downloadCancelled, true)
})

test('the default renderer session allows microphone-only capture without opening other permissions', () => {
  const { handlers, target } = fakeSession()

  installSessionPermissionPolicy(target, { allowAudioCapture: true })

  assert.equal(requestPermission(handlers.setPermissionRequestHandler, 'media', { mediaTypes: ['audio'] }), true)
  assert.equal(requestPermission(handlers.setPermissionRequestHandler, 'audioCapture'), true)
  assert.equal(requestPermission(handlers.setPermissionRequestHandler, 'media', { mediaTypes: ['video'] }), false)
  assert.equal(requestPermission(handlers.setPermissionRequestHandler, 'geolocation'), false)
  assert.equal(handlers.setPermissionCheckHandler({}, 'media', 'file:///', { mediaType: 'audio' }), true)
  assert.equal(handlers.setPermissionCheckHandler({}, 'media', 'file:///', { mediaType: 'video' }), false)
  assert.equal(handlers.setPermissionCheckHandler({}, 'clipboard-read', 'file:///', {}), false)
})

test('session policy installation is idempotent per Electron session object', () => {
  const install = createSessionPermissionPolicyInstaller()
  const { calls, target } = fakeSession()

  assert.equal(install(target, { blockDownloads: true }), true)
  assert.equal(install(target, { blockDownloads: true }), false)
  assert.equal(calls.get('setPermissionRequestHandler'), 1)
  assert.equal(calls.get('setPermissionCheckHandler'), 1)
  assert.equal(target.listenerCount('will-download'), 1)
})

test('guest hardening configures approved partitions and denies popups external protocols and device pickers', () => {
  const app = new EventEmitter()
  const host = new EventEmitter()
  const guest = new EventEmitter()
  const guestSession = fakeSession()
  const openedPartitions = []
  let openHandler = null

  guest.setWindowOpenHandler = handler => {
    openHandler = handler
  }

  assert.equal(
    installHermesGuestHardening({
      app,
      electronSession: {
        fromPartition(partition) {
          openedPartitions.push(partition)
          return guestSession.target
        }
      }
    }),
    true
  )

  app.emit('web-contents-created', {}, host)

  let prevented = false
  const preferences = { contextIsolation: false, nodeIntegration: true, preload: '/tmp/evil.cjs', sandbox: false }
  const params = {
    partition: 'persist:hermes-browser-douyin-operator',
    preload: '/tmp/evil.cjs',
    src: 'https://live.douyin.com/123'
  }
  host.emit('will-attach-webview', { preventDefault: () => (prevented = true) }, preferences, params)

  assert.equal(prevented, false)
  assert.deepEqual(openedPartitions, ['persist:hermes-browser-douyin-operator'])
  assert.equal(preferences.nodeIntegration, false)
  assert.equal(preferences.contextIsolation, true)
  assert.equal(preferences.sandbox, true)
  assert.equal('preload' in preferences, false)
  assert.equal('preload' in params, false)

  host.emit('did-attach-webview', {}, guest)
  assert.deepEqual(openHandler({ url: 'https://example.com' }), { action: 'deny' })

  let externalPrevented = false
  guest.emit('will-navigate', { preventDefault: () => (externalPrevented = true) }, 'hermes://settings')
  assert.equal(externalPrevented, true)

  let httpsPrevented = false
  guest.emit('will-navigate', { preventDefault: () => (httpsPrevented = true) }, 'https://www.douyin.com/')
  assert.equal(httpsPrevented, false)

  for (const [eventName, emptyValue] of [
    ['select-bluetooth-device', ''],
    ['select-hid-device', undefined],
    ['select-serial-port', ''],
    ['select-usb-device', undefined]
  ]) {
    let selection = Symbol('not-called')
    let selectionPrevented = false
    const event = { preventDefault: () => (selectionPrevented = true) }
    if (eventName === 'select-serial-port') {
      guest.emit(eventName, event, [], guest, value => (selection = value))
    } else {
      guest.emit(eventName, event, [], value => (selection = value))
    }
    assert.equal(selectionPrevented, true, eventName)
    assert.equal(selection, emptyValue, eventName)
  }
})

test('Gmail guests reroute cross-partition navigations before the request leaves the shared session', () => {
  const guest = new EventEmitter()
  const sent = []

  guest.hostWebContents = {
    send(channel, payload) {
      sent.push({ channel, payload })
    }
  }

  hardenAttachedGuestWebContents(guest, 'persist:hermes-browser-gmail')

  let iframePrevented = false
  guest.emit(
    'will-redirect',
    {
      isMainFrame: false,
      preventDefault: () => (iframePrevented = true),
      url: 'https://example.com/embedded'
    },
    'https://example.com/embedded',
    false,
    false
  )

  assert.equal(iframePrevented, false)
  assert.equal(sent.length, 0)

  let externalPrevented = false
  guest.emit('will-navigate', { preventDefault: () => (externalPrevented = true) }, 'https://example.com/path')

  assert.equal(externalPrevented, true)
  assert.deepEqual(sent, [
    {
      channel: 'hermes:browser:drive',
      payload: { action: 'navigate', url: 'https://example.com/path' }
    }
  ])

  let loginRedirectPrevented = false
  guest.emit(
    'will-redirect',
    { preventDefault: () => (loginRedirectPrevented = true) },
    'https://accounts.google.com/v3/signin'
  )

  assert.equal(loginRedirectPrevented, false)
  assert.equal(sent.length, 1)
})

test('ordinary guests hand Gmail entry to the shared session without hijacking unrelated Google OAuth', () => {
  const guest = new EventEmitter()
  const sent = []

  guest.hostWebContents = {
    send(channel, payload) {
      sent.push({ channel, payload })
    }
  }

  hardenAttachedGuestWebContents(guest, 'persist:hermes-browser-profile')

  let oauthPrevented = false
  guest.emit('will-navigate', { preventDefault: () => (oauthPrevented = true) }, 'https://accounts.google.com/o/oauth2/v2/auth')

  assert.equal(oauthPrevented, false)
  assert.equal(sent.length, 0)

  let gmailPrevented = false
  guest.emit('will-redirect', { preventDefault: () => (gmailPrevented = true) }, 'https://mail.google.com/mail/u/0/')

  assert.equal(gmailPrevented, true)
  assert.deepEqual(sent, [
    {
      channel: 'hermes:browser:drive',
      payload: { action: 'navigate', url: 'https://mail.google.com/mail/u/0/' }
    }
  ])
})

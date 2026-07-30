const assert = require('node:assert/strict')
const test = require('node:test')

const {
  createMapProxyHeaderHandler,
  localMapProxyDescriptor
} = require('./map-proxy-auth.cjs')

test('localMapProxyDescriptor accepts only token-authenticated loopback backends', () => {
  const descriptor = localMapProxyDescriptor({
    authMode: 'token',
    baseUrl: 'http://127.0.0.1:43123',
    mode: 'local',
    token: 'session-secret'
  })
  assert.equal(
    descriptor.serviceHost,
    'http://127.0.0.1:43123/api/plugins/map-location/_BMapService/'
  )
  assert.equal(
    localMapProxyDescriptor({
      authMode: 'token',
      baseUrl: 'https://example.com',
      mode: 'remote',
      token: 'secret'
    }),
    null
  )
})

test('map proxy handler injects auth only for exact GET/HEAD proxy path', () => {
  const descriptor = localMapProxyDescriptor({
    authMode: 'token',
    baseUrl: 'http://127.0.0.1:43123',
    mode: 'local',
    token: 'session-secret'
  })
  const descriptors = new Map([[descriptor.prefix, descriptor]])
  const handler = createMapProxyHeaderHandler(descriptors)

  let result
  handler(
    {
      method: 'GET',
      requestHeaders: { 'x-hermes-session-token': 'attacker', Accept: '*/*' },
      url: `${descriptor.prefix}api?v=4.0`
    },
    value => {
      result = value
    }
  )
  assert.equal(result.requestHeaders['X-Hermes-Session-Token'], 'session-secret')
  assert.equal(
    Object.keys(result.requestHeaders).filter(name => name.toLowerCase() === 'x-hermes-session-token').length,
    1
  )

  for (const details of [
    { method: 'POST', requestHeaders: {}, url: `${descriptor.prefix}api` },
    {
      method: 'GET',
      requestHeaders: {},
      url: 'http://127.0.0.1:43123/api/plugins/map-location/health'
    }
  ]) {
    handler(details, value => {
      result = value
    })
    assert.deepEqual(result, {})
  }
})

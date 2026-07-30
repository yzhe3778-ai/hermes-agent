const MAP_PROXY_PATH = '/api/plugins/map-location/_BMapService/'

function localMapProxyDescriptor(connection) {
  if (
    connection?.mode !== 'local' ||
    connection?.authMode !== 'token' ||
    typeof connection?.token !== 'string' ||
    !connection.token
  ) {
    return null
  }
  let url
  try {
    url = new URL(connection.baseUrl)
  } catch {
    return null
  }
  if (url.protocol !== 'http:' || !['127.0.0.1', 'localhost'].includes(url.hostname)) {
    return null
  }
  const origin = url.origin
  return {
    origin,
    pathPrefix: MAP_PROXY_PATH,
    prefix: `${origin}${MAP_PROXY_PATH}`,
    serviceHost: `${origin}${MAP_PROXY_PATH}`,
    token: connection.token
  }
}

function createMapProxyHeaderHandler(descriptors) {
  return (details, callback) => {
    if (!['GET', 'HEAD'].includes(details.method)) {
      callback({})
      return
    }
    let requestUrl
    try {
      requestUrl = new URL(details.url)
    } catch {
      callback({})
      return
    }
    const descriptor = [...descriptors.values()].find(
      item => requestUrl.origin === item.origin && requestUrl.pathname.startsWith(item.pathPrefix)
    )
    if (!descriptor) {
      callback({})
      return
    }
    const requestHeaders = Object.fromEntries(
      Object.entries(details.requestHeaders || {}).filter(
        ([name]) => name.toLowerCase() !== 'x-hermes-session-token'
      )
    )
    requestHeaders['X-Hermes-Session-Token'] = descriptor.token
    callback({ requestHeaders })
  }
}

function installMapProxyAuth(webRequest, descriptors) {
  webRequest.onBeforeSendHeaders(
    { urls: ['http://127.0.0.1:*/*', 'http://localhost:*/*'] },
    createMapProxyHeaderHandler(descriptors)
  )
}

module.exports = {
  MAP_PROXY_PATH,
  createMapProxyHeaderHandler,
  installMapProxyAuth,
  localMapProxyDescriptor
}

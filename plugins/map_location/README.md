# Map Location

Hermes Desktop location-screening workspace backed by Baidu Maps.

## Credentials

- `BAIDU_MAP_API_KEY`: server-side application AK for geocoding, Place API,
  traffic, weather, and walking route matrix requests.
- `BAIDU_MAP_BROWSER_API_KEY`: browser application AK for JavaScript API 4.0.

Store both credentials in the active Hermes profile's `.env`; never expose
them to renderer state or commit them to the repository. The browser AK is
still kept server-side: Desktop loads JSAPI through the authenticated
`/_BMapService/` proxy.

Create the browser AK in the
[Baidu Maps console](https://lbsyun.baidu.com/apiconsole/key) with application
type **Browser**, enable JavaScript API, and use `*` only as the Referer
allowlist during local development. Restrict the allowlist before publishing.

Traffic, weather, and route-matrix permissions are optional. A denied or
quota-limited capability is returned as `unavailable` without fabricating a
fallback value or blocking the remaining scan.

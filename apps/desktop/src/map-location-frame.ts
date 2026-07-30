/// <reference types="@baidumap/jsapi-v4-types" />

import BMapLoader from '@baidumap/jsapi-loader'

interface FramePoint {
  latitude: number
  longitude: number
}

interface FramePoi extends FramePoint {
  address: string
  categoryId: string
  distanceMeters: null | number
  name: string
}

interface FrameCandidate extends FramePoint {
  address: string
  label: string
}

interface FrameState {
  candidates: FrameCandidate[]
  center: FramePoint
  layer: 'normal' | 'satellite'
  pois: FramePoi[]
  preview: FramePoint | null
  traffic: boolean
  visibleCategories: string[]
}

interface FrameMessage {
  serviceHost?: string
  source: 'hermes-map-location'
  state?: FrameState
  type: 'init' | 'state'
}

interface MapClickEvent {
  point: { lat: number; lng: number }
}

const statusNode = document.querySelector<HTMLDivElement>('#status')
let map: BMap.Map | null = null
let trafficLayer: BMap.TrafficLayer | null = null
let currentServiceHost = ''

function emit(type: string, payload: Record<string, unknown> = {}) {
  window.parent.postMessage({ ...payload, source: 'hermes-map-location', type }, '*')
}

function markerIcon(label: string, color: string): BMap.Icon {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="34" height="42" viewBox="0 0 34 42">
    <path d="M17 1C8.2 1 1 8.2 1 17c0 11.8 16 24 16 24s16-12.2 16-24C33 8.2 25.8 1 17 1z" fill="${color}" stroke="white" stroke-width="2"/>
    <text x="17" y="22" fill="white" text-anchor="middle" font-size="13" font-weight="700">${label}</text>
  </svg>`

  return new BMap.Icon(
    `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`,
    new BMap.Size(34, 42),
    { anchor: new BMap.Size(17, 42) }
  )
}

function addMarker(point: FramePoint, label: string, color: string, html?: string) {
  if (!map) {return}

  const marker = new BMap.Marker(new BMap.Point(point.longitude, point.latitude), {
    icon: markerIcon(label, color)
  })

  map.addOverlay(marker)

  if (html) {
    marker.addEventListener('click', () => {
      map?.openInfoWindow(new BMap.InfoWindow(html, { width: 250 }), marker.getPosition())
    })
  }
}

function render(next: FrameState) {
  if (!map) {return}
  map.clearOverlays()
  const center = new BMap.Point(next.center.longitude, next.center.latitude)
  map.centerAndZoom(center, 16)
  map.setMapType(next.layer === 'satellite' ? BMAP_SATELLITE_MAP : BMAP_NORMAL_MAP)

  if (!trafficLayer) {
    trafficLayer = new BMap.TrafficLayer({ autoRefresh: true, refreshInterval: 60_000 })
  }

  if (next.traffic) {map.addLayer(trafficLayer)}
  else {map.removeLayer(trafficLayer)}

  map.addOverlay(
    new BMap.Circle(center, 1000, {
      fillColor: '#2563eb',
      fillOpacity: 0.06,
      strokeColor: '#2563eb',
      strokeOpacity: 0.6,
      strokeWeight: 2
    })
  )

  next.candidates.forEach(candidate => {
    addMarker(
      candidate,
      candidate.label,
      '#1d4ed8',
      `<strong>候选点 ${candidate.label}</strong><br>${candidate.address}`
    )
  })
  next.pois
    .filter(poi => next.visibleCategories.includes(poi.categoryId))
    .forEach(poi => {
      addMarker(
        poi,
        '·',
        '#f97316',
        `<strong>${poi.name}</strong><br>${poi.address || '暂无地址'}<br>${poi.distanceMeters ?? '未知'} 米`
      )
    })

  if (next.preview) {addMarker(next.preview, '?', '#64748b', '<strong>待确认点</strong><br>确认后才会调用分析接口。')}
}

async function initialize(serviceHost: string, state: FrameState) {
  if (map && currentServiceHost === serviceHost) {
    render(state)

    return
  }

  if (!map && currentServiceHost === serviceHost) {return}
  currentServiceHost = serviceHost

  if (statusNode) {statusNode.textContent = '正在加载百度 JSAPI 4.0…'}

  try {
    const BMapNamespace = await BMapLoader.load({
      serviceHost,
      timeout: 15_000,
      version: '4.0'
    })

    const createdMap = new BMapNamespace.Map('map') as BMap.Map
    map = createdMap
    createdMap.enableScrollWheelZoom()
    createdMap.enableContinuousZoom()
    createdMap.addControl(new BMapNamespace.NavigationControl())
    createdMap.addEventListener('click', (event: MapClickEvent) => {
      emit('map-click', {
        latitude: event.point.lat,
        longitude: event.point.lng
      })
    })

    if (statusNode) {statusNode.remove()}
    render(state)
    emit('ready')
  } catch (error) {
    const detail = error instanceof Error
      ? error.message.replace(/https?:\/\/\S+/g, '[local map proxy]')
      : '未知加载错误'

    console.error(`[hermes-map] ${detail}`)

    if (statusNode) {statusNode.textContent = `地图加载失败：${detail}`}
    emit('error', { message: `地图加载失败：${detail}` })
  }
}

window.addEventListener('message', event => {
  if (event.source !== window.parent) {return}
  const message = event.data as FrameMessage

  if (message?.source !== 'hermes-map-location' || !message.state) {return}

  if (message.type === 'init' && message.serviceHost) {
    void initialize(message.serviceHost, message.state)
  } else if (message.type === 'state') {
    render(message.state)
  }
})

emit('frame-ready')

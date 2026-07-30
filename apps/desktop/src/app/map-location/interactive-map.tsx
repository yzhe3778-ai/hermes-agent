import type { MapLocationCandidate, MapLocationHealth, MapLocationScan } from '@hermes/shared'
import { useEffect, useMemo, useRef, useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'

interface PreviewPoint {
  latitude: number
  longitude: number
}

interface InteractiveMapProps {
  candidates: MapLocationCandidate[]
  health: MapLocationHealth | null
  onConfirmPoint: (point: PreviewPoint) => Promise<void>
  profileId: string
  scan: MapLocationScan | null
}

const CATEGORY_COLORS: Record<string, string> = {
  commercial: '商业',
  direct_competitor: '竞品',
  hospital: '医院',
  office: '写字楼',
  park: '公园',
  parking: '停车',
  residential: '居民区',
  school: '学校',
  substitute: '替代业态',
  subway: '地铁',
  bus: '公交',
  transit: '公交地铁'
}

const MAP_FRAME_SANDBOX = import.meta.env.DEV ? 'allow-scripts allow-same-origin' : 'allow-scripts'

const MAP_FRAME_SOURCE = import.meta.env.DEV ? 'http://localhost:5174/map-frame.html' : './map-frame.html'

export function InteractiveMap({
  candidates,
  health,
  onConfirmPoint,
  profileId,
  scan
}: InteractiveMapProps) {
  const iframeRef = useRef<HTMLIFrameElement>(null)

  const [bootstrap, setBootstrap] = useState<Awaited<ReturnType<typeof window.hermesDesktop.map.bootstrap>> | null>(
    null
  )

  const [frameReady, setFrameReady] = useState(false)
  const [mapLoaded, setMapLoaded] = useState(false)
  const [layer, setLayer] = useState<'normal' | 'satellite'>('normal')
  const [traffic, setTraffic] = useState(false)
  const [preview, setPreview] = useState<PreviewPoint | null>(null)
  const [visibleCategories, setVisibleCategories] = useState<string[]>(Object.keys(CATEGORY_COLORS))

  useEffect(() => {
    let cancelled = false

    if (!health?.capabilities.interactiveMap) {
      setBootstrap({
        available: false,
        message: '需要配置 BAIDU_MAP_BROWSER_API_KEY 后才能加载实时地图。',
        version: '4.0'
      })

      return
    }

    void window.hermesDesktop.map
      .bootstrap(profileId)
      .then(result => {
        if (!cancelled) {setBootstrap(result)}
      })
      .catch(() => {
        if (!cancelled) {
          setBootstrap({
            available: false,
            message: '无法建立本地地图安全连接。',
            version: '4.0'
          })
        }
      })

    return () => {
      cancelled = true
    }
  }, [health?.capabilities.interactiveMap, profileId])

  useEffect(() => {
    function onMessage(event: MessageEvent) {
      if (event.source !== iframeRef.current?.contentWindow) {return}
      const message = event.data as Record<string, unknown>

      if (message?.source !== 'hermes-map-location') {return}

      if (message.type === 'frame-ready' || message.type === 'ready') {setFrameReady(true)}

      if (message.type === 'ready') {setMapLoaded(true)}

      if (
        message.type === 'map-click' &&
        typeof message.latitude === 'number' &&
        typeof message.longitude === 'number'
      ) {
        setPreview({ latitude: message.latitude, longitude: message.longitude })
      }
    }

    window.addEventListener('message', onMessage)

    return () => window.removeEventListener('message', onMessage)
  }, [])

  const frameState = useMemo(() => {
    const fallback = { latitude: 39.915, longitude: 116.404 }
    const center = preview ?? (scan ? scan.location : null) ?? fallback

    return {
      candidates: candidates.map(candidate => ({
        address: candidate.scan.location.address,
        label: candidate.label,
        latitude: candidate.scan.location.latitude,
        longitude: candidate.scan.location.longitude
      })),
      center: { latitude: center.latitude, longitude: center.longitude },
      layer,
      pois:
        scan?.categories.flatMap(category =>
          category.pois
            .filter(poi => poi.latitude !== null && poi.longitude !== null)
            .map(poi => ({
              address: poi.address,
              categoryId: poi.categoryId,
              distanceMeters: poi.distanceMeters,
              latitude: poi.latitude as number,
              longitude: poi.longitude as number,
              name: poi.name
            }))
        ) ?? [],
      preview,
      traffic,
      visibleCategories
    }
  }, [candidates, layer, preview, scan, traffic, visibleCategories])

  useEffect(() => {
    if (!frameReady || !bootstrap?.available || !bootstrap.serviceHost) {return}
    iframeRef.current?.contentWindow?.postMessage(
      {
        serviceHost: bootstrap.serviceHost,
        source: 'hermes-map-location',
        state: frameState,
        type: mapLoaded ? 'state' : 'init'
      },
      '*'
    )
  }, [bootstrap, frameReady, frameState, mapLoaded])

  function toggleCategory(categoryId: string) {
    setVisibleCategories(current =>
      current.includes(categoryId) ? current.filter(item => item !== categoryId) : [...current, categoryId]
    )
  }

  return (
    <section className="overflow-hidden rounded-lg border border-border/80 bg-card shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/70 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-foreground">实时地图与周边环境</h2>
          <p className="mt-0.5 text-xs text-(--ui-text-tertiary)">点击地图只放待确认点，确认后才消耗分析配额。</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => setLayer('normal')} size="sm" type="button" variant={layer === 'normal' ? 'default' : 'outline'}>
            标准
          </Button>
          <Button onClick={() => setLayer('satellite')} size="sm" type="button" variant={layer === 'satellite' ? 'default' : 'outline'}>
            卫星
          </Button>
          <Button onClick={() => setTraffic(current => !current)} size="sm" type="button" variant={traffic ? 'default' : 'outline'}>
            实时路况
          </Button>
        </div>
      </div>
      {bootstrap?.available ? (
        <iframe
          className="h-[32rem] w-full border-0"
          onLoad={() => setFrameReady(true)}
          ref={iframeRef}
          sandbox={MAP_FRAME_SANDBOX}
          src={MAP_FRAME_SOURCE}
          title="百度地图选址画布"
        />
      ) : (
        <div className="flex h-72 items-center justify-center p-8 text-center">
          <div className="max-w-sm">
            <Codicon className="text-2xl text-(--ui-text-tertiary)" name="map" />
            <p className="mt-3 text-sm font-medium">交互地图暂不可用</p>
            <p className="mt-2 text-xs leading-5 text-(--ui-text-secondary)">
              {bootstrap?.message ?? '正在准备本地地图安全代理…'}
            </p>
          </div>
        </div>
      )}
      <div className="border-t border-border/70 p-3">
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(CATEGORY_COLORS).map(([id, label]) => (
            <button key={id} onClick={() => toggleCategory(id)} type="button">
              <Badge variant={visibleCategories.includes(id) ? 'default' : 'outline'}>{label}</Badge>
            </button>
          ))}
        </div>
        {preview && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-md border border-primary/30 bg-primary/5 p-3">
            <p className="text-xs">
              待确认坐标：{preview.latitude.toFixed(6)}, {preview.longitude.toFixed(6)}
            </p>
            <Button onClick={() => void onConfirmPoint(preview)} size="sm" type="button">
              设为候选点并分析
            </Button>
          </div>
        )}
      </div>
    </section>
  )
}

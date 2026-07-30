import type { MapLocationHealth } from '@hermes/shared'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { InteractiveMap } from './interactive-map'

const health: MapLocationHealth = {
  capabilities: {
    actualFootfall: false,
    geocoding: true,
    interactiveMap: false,
    nearbyPlaces: true,
    panorama: false,
    reachability: true,
    traffic: true,
    weather: true
  },
  configured: true,
  message: '服务端数据已配置；交互地图还需要浏览器端 AK。',
  provider: 'baidu-web-api'
}

describe('InteractiveMap', () => {
  it('keeps text analysis available when the browser map key is missing', async () => {
    render(
      <InteractiveMap
        candidates={[]}
        health={health}
        onConfirmPoint={vi.fn()}
        profileId="default"
        scan={null}
      />
    )
    expect(await screen.findByText('交互地图暂不可用')).toBeTruthy()
    expect(screen.getByText(/BAIDU_MAP_BROWSER_API_KEY/)).toBeTruthy()
    expect(screen.queryByTitle('百度地图选址画布')).toBeNull()
  })
})

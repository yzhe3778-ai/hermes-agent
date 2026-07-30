import { beforeEach, describe, expect, it, vi } from 'vitest'

import { DesktopMapLocationClient } from './client'

describe('DesktopMapLocationClient', () => {
  beforeEach(() => {
    window.hermesDesktop = {
      ...window.hermesDesktop,
      api: vi.fn()
    }
  })

  it('uses the authenticated plugin API without a key in the payload', async () => {
    const api = vi.mocked(window.hermesDesktop.api)
    api.mockResolvedValue({
      capabilities: {
        actualFootfall: false,
        geocoding: true,
        interactiveMap: false,
        nearbyPlaces: true,
        panorama: false,
        reachability: false,
        traffic: false,
        weather: false
      },
      configured: true,
      message: 'ok',
      provider: 'baidu-web-api'
    })

    const health = await new DesktopMapLocationClient().getHealth()

    expect(health.configured).toBe(true)
    expect(api).toHaveBeenCalledWith({
      path: '/api/plugins/map-location/health',
      profile: 'default'
    })
  })

  it('submits only structured scan inputs', async () => {
    const api = vi.mocked(window.hermesDesktop.api)
    api.mockResolvedValue({ id: 'scan-1' })

    await new DesktopMapLocationClient().createScan({
      address: '上地十街10号',
      businessType: 'tea_drink',
      city: '北京'
    })

    expect(api).toHaveBeenCalledWith({
      body: {
        address: '上地十街10号',
        businessType: 'tea_drink',
        city: '北京'
      },
      method: 'POST',
      path: '/api/plugins/map-location/site-scans',
      profile: 'default'
    })
  })
})

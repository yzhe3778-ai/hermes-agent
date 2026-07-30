import type {
  CreateMapLocationScanInput,
  MapLocationClient,
  MapLocationHealth,
  MapLocationScan
} from '@hermes/shared'

import { $activeGatewayProfile } from '@/store/profile'

const API_PREFIX = '/api/plugins/map-location'

function resourceId(value: string): string {
  return encodeURIComponent(value)
}

function safeError(error: unknown): Error {
  const rawMessage = error instanceof Error ? error.message : ''
  const match = rawMessage.match(/^(\d{3}):\s*([\s\S]*)$/)

  if (match) {
    try {
      const parsed = JSON.parse(match[2]) as Record<string, unknown>

      if (typeof parsed.message === 'string' && parsed.message.length <= 500) {
        return new Error(parsed.message)
      }
    } catch {
      // Never echo an unstructured upstream body because it may contain secrets.
    }
  }

  return new Error(match ? `地图选址服务请求失败（HTTP ${match[1]}）。` : '无法连接地图选址服务。')
}

export class DesktopMapLocationClient implements MapLocationClient {
  private async request<T>(path: string, method?: string, body?: unknown): Promise<T> {
    const bridge = window.hermesDesktop

    if (!bridge?.api) {
      throw new Error('当前 Hermes Desktop 版本不支持地图选址服务。')
    }

    try {
      return await bridge.api<T>({
        ...(body === undefined ? {} : { body }),
        ...(method ? { method } : {}),
        path: `${API_PREFIX}${path}`,
        profile: $activeGatewayProfile.get()
      })
    } catch (error) {
      throw safeError(error)
    }
  }

  getHealth(): Promise<MapLocationHealth> {
    return this.request('/health')
  }

  createScan(input: CreateMapLocationScanInput): Promise<MapLocationScan> {
    return this.request('/site-scans', 'POST', input)
  }

  getScan(scanId: string): Promise<MapLocationScan> {
    return this.request(`/site-scans/${resourceId(scanId)}`)
  }
}

export const mapLocationClient = new DesktopMapLocationClient()

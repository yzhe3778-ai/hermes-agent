import { describe, expect, it } from 'vitest'

import {
  AI_STORE_BRAIN_ROUTE,
  appViewForPath,
  DOUYIN_LEAD_AGENT_ROUTE,
  LEAD_AGENT_ROUTE,
  MAP_LOCATION_ROUTE,
  routeSessionId
} from './routes'

describe('desktop routes', () => {
  it('maps the Douyin lead workspace to its own view without replacing enterprise lead acquisition', () => {
    expect(DOUYIN_LEAD_AGENT_ROUTE).toBe('/douyin-lead-agent')
    expect(appViewForPath(DOUYIN_LEAD_AGENT_ROUTE)).toBe('douyin-lead-agent')
    expect(appViewForPath(LEAD_AGENT_ROUTE)).toBe('lead-agent')
  })

  it('reserves the Douyin lead route instead of parsing it as a session id', () => {
    expect(routeSessionId(DOUYIN_LEAD_AGENT_ROUTE)).toBeNull()
    expect(routeSessionId('/session-123')).toBe('session-123')
  })

  it('reserves AI 店脑 as its own top-level workspace', () => {
    expect(AI_STORE_BRAIN_ROUTE).toBe('/ai-store-brain')
    expect(appViewForPath(AI_STORE_BRAIN_ROUTE)).toBe('ai-store-brain')
    expect(routeSessionId(AI_STORE_BRAIN_ROUTE)).toBeNull()
  })

  it('reserves map location as its own top-level workspace', () => {
    expect(MAP_LOCATION_ROUTE).toBe('/map-location')
    expect(appViewForPath(MAP_LOCATION_ROUTE)).toBe('map-location')
    expect(routeSessionId(MAP_LOCATION_ROUTE)).toBeNull()
  })
})

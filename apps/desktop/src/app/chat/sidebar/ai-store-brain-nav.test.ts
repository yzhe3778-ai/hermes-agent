import { describe, expect, it } from 'vitest'

import { AI_STORE_BRAIN_ROUTE, MAP_LOCATION_ROUTE } from '../../routes'

import { isSidebarNavActive, SIDEBAR_NAV } from './index'

describe('AI 店脑 Sidebar 入口', () => {
  it('使用独立路由，并且只在 AI 店脑工作区显示选中态', () => {
    const item = SIDEBAR_NAV.find(candidate => candidate.id === 'ai-store-brain')

    expect(item).toBeTruthy()
    expect(item?.label).toBe('AI 店脑')
    expect(item?.route).toBe(AI_STORE_BRAIN_ROUTE)
    expect(isSidebarNavActive(item!, 'ai-store-brain')).toBe(true)
    expect(isSidebarNavActive(item!, 'douyin-lead-agent')).toBe(false)
    expect(isSidebarNavActive(item!, 'chat')).toBe(false)
  })

  it('地图选址使用独立路由，并在对应工作区显示选中态', () => {
    const item = SIDEBAR_NAV.find(candidate => candidate.id === 'map-location')

    expect(item).toBeTruthy()
    expect(item?.label).toBe('地图选址')
    expect(item?.route).toBe(MAP_LOCATION_ROUTE)
    expect(isSidebarNavActive(item!, 'map-location')).toBe(true)
    expect(isSidebarNavActive(item!, 'lead-agent')).toBe(false)
  })
})

import { act, cleanup, render, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { resetBrowserRegistryForTests, setBrowserSessionState } from '@/store/browser'
import { RIGHT_RAIL_BROWSER_TAB_ID, selectRightRailTab } from '@/store/layout'
import { setPreviewTarget } from '@/store/preview'
import { $activeGatewayProfile } from '@/store/profile'
import { $activeSessionId, $selectedStoredSessionId } from '@/store/session'

import { PersistentChatPreviewRail } from './persistent-preview-rail'

describe('PersistentChatPreviewRail', () => {
  beforeEach(() => {
    window.localStorage.clear()
    resetBrowserRegistryForTests()
    $activeGatewayProfile.set('douyin-lead-agent')
    $activeSessionId.set('douyin-session-1')
    $selectedStoredSessionId.set(null)
    setBrowserSessionState('douyin-session-1', { url: 'https://www.douyin.com/jingxuan' })
    setPreviewTarget(null)
    selectRightRailTab(RIGHT_RAIL_BROWSER_TAB_ID)
  })

  afterEach(() => {
    cleanup()
    setPreviewTarget(null)
    vi.clearAllMocks()
  })

  it('keeps the authenticated Douyin webview mounted after leaving the chat route', () => {
    const setTitlebarToolGroup = vi.fn()

    const view = render(
      <PersistentChatPreviewRail
        activeGatewayProfile="douyin-lead-agent"
        chatOpen
        setTitlebarToolGroup={setTitlebarToolGroup}
      />
    )

    const attachedWebview = document.querySelector('webview')

    expect(attachedWebview).toBeInstanceOf(HTMLElement)
    expect(attachedWebview?.getAttribute('partition')).toBe('persist:hermes-browser-douyin-operator')

    view.rerender(
      <PersistentChatPreviewRail
        activeGatewayProfile="douyin-lead-agent"
        chatOpen={false}
        setTitlebarToolGroup={setTitlebarToolGroup}
      />
    )

    expect(document.querySelector('webview')).toBe(attachedWebview)
  })

  it('reattaches the persistent Douyin operator profile to a newly-created Desktop session', async () => {
    resetBrowserRegistryForTests()

    render(
      <PersistentChatPreviewRail
        activeGatewayProfile="douyin-lead-agent"
        chatOpen={false}
        setTitlebarToolGroup={vi.fn()}
      />
    )

    await waitFor(() => expect(document.querySelector('webview')).toBeInstanceOf(HTMLElement))

    const webview = document.querySelector('webview')

    expect(webview?.getAttribute('partition')).toBe('persist:hermes-browser-douyin-operator')
    expect(webview?.getAttribute('src')).toBe('https://www.douyin.com/')
  })

  it('keeps the operator webview mounted while another right-rail tab is visible', () => {
    render(
      <PersistentChatPreviewRail
        activeGatewayProfile="douyin-lead-agent"
        chatOpen
        setTitlebarToolGroup={vi.fn()}
      />
    )
    const attachedWebview = document.querySelector('webview')

    act(() =>
      setPreviewTarget({
        kind: 'url',
        label: '采集结果',
        source: 'http://127.0.0.1:51817/results',
        url: 'http://127.0.0.1:51817/results'
      })
    )

    expect(document.querySelector('webview')).toBe(attachedWebview)
  })
})

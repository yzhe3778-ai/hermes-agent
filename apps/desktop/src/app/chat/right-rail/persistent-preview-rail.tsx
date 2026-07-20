import { useStore } from '@nanostores/react'
import type { ComponentProps } from 'react'
import { useEffect } from 'react'

import { $browserSessionId, ensureDouyinOperatorBrowserSession } from '@/store/browser'
import { normalizeProfileKey } from '@/store/profile'

import { ChatPreviewRail } from './preview'

const DOUYIN_OPERATOR_PROFILE_ID = 'douyin-lead-agent'

export function shouldKeepChatPreviewRailMounted(chatOpen: boolean, activeGatewayProfile: string): boolean {
  return chatOpen || normalizeProfileKey(activeGatewayProfile) === DOUYIN_OPERATOR_PROFILE_ID
}

interface PersistentChatPreviewRailProps extends ComponentProps<typeof ChatPreviewRail> {
  activeGatewayProfile: string
  chatOpen: boolean
}

/**
 * Keep the authenticated Douyin operator webview attached while the user is on
 * the lead workspace route. Electron webviews lose their live IPC responder
 * when React unmounts them, even though their persistent partition still keeps
 * cookies. The zero-width disabled Pane remains in the DOM, so retaining this
 * component is enough to keep snapshot/watch requests responsive.
 */
export function PersistentChatPreviewRail({
  activeGatewayProfile,
  chatOpen,
  onRestartServer,
  setTitlebarToolGroup
}: PersistentChatPreviewRailProps) {
  const browserSessionId = useStore($browserSessionId)
  const keepMounted = shouldKeepChatPreviewRailMounted(chatOpen, activeGatewayProfile)
  const douyinOperatorActive = normalizeProfileKey(activeGatewayProfile) === DOUYIN_OPERATOR_PROFILE_ID

  useEffect(() => {
    if (keepMounted && douyinOperatorActive) {
      ensureDouyinOperatorBrowserSession(browserSessionId)
    }
  }, [browserSessionId, douyinOperatorActive, keepMounted])

  if (!keepMounted) {
    return null
  }

  return (
    <ChatPreviewRail
      onRestartServer={onRestartServer}
      setTitlebarToolGroup={chatOpen ? setTitlebarToolGroup : undefined}
    />
  )
}

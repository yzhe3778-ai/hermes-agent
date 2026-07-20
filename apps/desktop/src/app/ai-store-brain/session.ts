import type { StoreBrainSessionBridge } from '@hermes/shared'

function sessionBridge(): Window['hermesDesktop']['storeBrain'] {
  const bridge = window.hermesDesktop?.storeBrain

  if (!bridge) {
    throw new Error('当前 Hermes Desktop 版本不支持 AI 店脑登录会话。')
  }

  return bridge
}

export const desktopStoreBrainSessionBridge: StoreBrainSessionBridge = {
  cancelCookieImport: importId => sessionBridge().cancelCookieImport(importId),
  commitCookieImport: importId => sessionBridge().commitCookieImport(importId),
  disconnect: () => sessionBridge().disconnect(),
  executeApprovedPlan: planId => sessionBridge().executeApprovedPlan(planId),
  verifyManualHandling: input => sessionBridge().verifyManualHandling(input),
  verifyPendingReview: input => sessionBridge().verifyPendingReview(input),
  openLogin: () => sessionBridge().openLogin(),
  scheduleApprovedPlan: input => sessionBridge().scheduleApprovedPlan(input),
  selectCookieFile: () => sessionBridge().selectCookieFile(),
  status: () => sessionBridge().status(),
  syncAuthorizedSnapshot: input => sessionBridge().syncAuthorizedSnapshot(input),
  verify: () => sessionBridge().verify()
}

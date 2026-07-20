import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  $browserCurrentSessionHasBrowser,
  $browserCurrentState,
  $browserDriveCommand,
  $browserSessionRegistry,
  closeCurrentBrowserSession,
  driveBrowser,
  ensureDouyinOperatorBrowserSession,
  normalizeBrowserUrl,
  openBrowserRail,
  resetBrowserRegistryForTests,
  sanitizeBrowserSessionRegistry,
  setBrowserSessionState
} from './browser'
import { RIGHT_RAIL_BROWSER_TAB_ID } from './layout'
import { $rightRailActiveTabId, PREVIEW_PANE_ID } from './layout'
import { $paneOpen } from './panes'
import { $activeSessionId, $selectedStoredSessionId } from './session'

describe('browser rail store', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-07-05T00:00:00Z'))
    resetBrowserRegistryForTests()
    $activeSessionId.set(null)
    $selectedStoredSessionId.set(null)
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('normalizes browser URLs safely', () => {
    expect(normalizeBrowserUrl('example.com')).toBe('https://example.com/')
    expect(normalizeBrowserUrl('https://example.com/path')).toBe('https://example.com/path')
    expect(normalizeBrowserUrl('about:blank')).toBe('about:blank')
    expect(normalizeBrowserUrl('javascript:alert(1)')).toBe('about:blank')
  })

  it('stores browser state per session', () => {
    setBrowserSessionState('session-1', { title: 'One', url: 'example.com' })
    setBrowserSessionState('session-2', { title: 'Two', url: 'https://nousresearch.com' })

    expect($browserSessionRegistry.get()['session-1']).toMatchObject({
      title: 'One',
      url: 'https://example.com/'
    })
    expect($browserSessionRegistry.get()['session-2']).toMatchObject({
      title: 'Two',
      url: 'https://nousresearch.com/'
    })
  })

  it('persists Gmail partition intent without reusing it for unrelated Google OAuth', () => {
    setBrowserSessionState('gmail-session', { url: 'https://mail.google.com/' })
    expect($browserSessionRegistry.get()['gmail-session']?.partitionScope).toBe('gmail')

    setBrowserSessionState('gmail-session', { url: 'https://accounts.google.com/v3/signin' })
    expect($browserSessionRegistry.get()['gmail-session']?.partitionScope).toBe('gmail')

    setBrowserSessionState('gmail-session', { url: 'https://example.com/' })
    expect($browserSessionRegistry.get()['gmail-session']?.partitionScope).toBe('profile')

    setBrowserSessionState('oauth-session', { url: 'https://accounts.google.com/o/oauth2/v2/auth' })
    expect($browserSessionRegistry.get()['oauth-session']?.partitionScope).toBe('profile')
  })

  it('migrates saved browser scope without granting legacy OAuth records Gmail cookies', () => {
    const restored = sanitizeBrowserSessionRegistry({
      gmailLogin: {
        partitionScope: 'gmail',
        updatedAt: 2,
        url: 'https://accounts.google.com/v3/signin'
      },
      invalidSharedExternal: {
        partitionScope: 'gmail',
        updatedAt: 3,
        url: 'https://example.com/'
      },
      legacyOAuth: {
        updatedAt: 1,
        url: 'https://accounts.google.com/o/oauth2/v2/auth'
      }
    })

    expect(restored.gmailLogin?.partitionScope).toBe('gmail')
    expect(restored.invalidSharedExternal?.partitionScope).toBe('profile')
    expect(restored.legacyOAuth?.partitionScope).toBe('profile')
  })

  it('opens the browser rail and selects the browser tab', () => {
    $activeSessionId.set('session-1')

    openBrowserRail('example.com')

    expect($paneOpen(PREVIEW_PANE_ID).get()).toBe(true)
    expect($rightRailActiveTabId.get()).toBe(RIGHT_RAIL_BROWSER_TAB_ID)
    expect($browserCurrentState.get()).toMatchObject({ url: 'https://example.com/' })
    expect($browserCurrentSessionHasBrowser.get()).toBe(true)
  })

  it('records external drive commands and opens the browser rail', () => {
    $activeSessionId.set('session-1')

    driveBrowser({ action: 'navigate', title: 'Example', url: 'example.com' })

    expect($paneOpen(PREVIEW_PANE_ID).get()).toBe(true)
    expect($rightRailActiveTabId.get()).toBe(RIGHT_RAIL_BROWSER_TAB_ID)
    expect($browserCurrentState.get()).toMatchObject({ title: 'Example', url: 'https://example.com/' })
    expect($browserDriveCommand.get()).toMatchObject({
      action: 'navigate',
      id: 1,
      sessionId: 'session-1',
      title: 'Example',
      url: 'example.com'
    })
  })

  it('preserves the verified target identity for browser write actions', () => {
    $activeSessionId.set('session-1')

    driveBrowser({
      action: 'act',
      domAction: {
        actionId: 'browser-action-123',
        expectedUrl: 'https://live.douyin.com/123',
        kind: 'click',
        snapshotVersion: 'snapshot-1',
        target: {
          hermesRef: 'snapshot-1:9',
          role: 'button',
          tag: 'button',
          text: '发送'
        }
      },
      requestId: 'request-1'
    })

    expect($browserDriveCommand.get()).toMatchObject({
      action: 'act',
      domAction: {
        actionId: 'browser-action-123',
        expectedUrl: 'https://live.douyin.com/123',
        kind: 'click',
        snapshotVersion: 'snapshot-1',
        target: {
          hermesRef: 'snapshot-1:9',
          role: 'button',
          tag: 'button',
          text: '发送'
        }
      },
      requestId: 'request-1',
      sessionId: 'session-1'
    })
  })

  it('accepts only a fully bound Douyin reply operation payload', () => {
    $activeSessionId.set('session-1')

    const reply = {
      actionId: 'action-1',
      expectedUrl: 'https://live.douyin.com/123456',
      mode: 'dispatch' as const,
      replySha256: 'b'.repeat(64),
      replyText: '批准后的唯一回复',
      snapshotVersion: 'snapshot-before-send',
      targetAuthorId: 'user-1',
      targetCommentId: 'comment-1',
      targetFingerprint: 'c'.repeat(64),
      targetTextSha256: 'a'.repeat(64)
    }

    expect(
      driveBrowser({
        action: 'act',
        domAction: { actionId: reply.actionId, kind: 'douyinReply', reply },
        requestId: 'reply-request-1'
      })
    ).toBe(true)
    expect($browserDriveCommand.get()).toMatchObject({
      action: 'act',
      domAction: { actionId: 'action-1', kind: 'douyinReply', reply }
    })

    resetBrowserRegistryForTests()
    expect(
      driveBrowser({
        action: 'act',
        domAction: {
          actionId: reply.actionId,
          kind: 'douyinReply',
          reply: { ...reply, untrustedSelector: 'button' }
        }
      } as never)
    ).toBe(false)
    expect($browserDriveCommand.get()).toBeNull()
  })

  it('rejects browser drive payloads with unknown nested fields', () => {
    $activeSessionId.set('session-1')

    driveBrowser({
      action: 'act',
      domAction: {
        expectedUrl: 'https://live.douyin.com/123',
        kind: 'click',
        target: {
          hermesRef: 'snapshot-1:9',
          tag: 'button',
          text: '发送',
          unexpected: 'must-not-be-silently-dropped'
        }
      }
    } as never)

    expect($browserDriveCommand.get()).toBeNull()
    expect($browserSessionRegistry.get()['session-1']).toBeUndefined()
  })

  it('does not treat sessions without browser records as open browsers', () => {
    $activeSessionId.set('session-1')
    openBrowserRail('example.com')

    $activeSessionId.set('session-2')

    expect($browserCurrentSessionHasBrowser.get()).toBe(false)
    expect($browserCurrentState.get()).toMatchObject({ url: 'about:blank' })
    expect($browserSessionRegistry.get()['session-2']).toBeUndefined()
  })

  it('restores the latest supported Douyin page when a new live session takes over the operator profile', () => {
    setBrowserSessionState('old-session', { url: 'https://live.douyin.com/410422114701' })
    vi.setSystemTime(new Date('2026-07-05T00:01:00Z'))
    setBrowserSessionState('unrelated-session', { url: 'https://life.douyin.com/p/login' })

    const restored = ensureDouyinOperatorBrowserSession('new-session')

    expect(restored.url).toBe('https://live.douyin.com/410422114701')
    expect($browserSessionRegistry.get()['new-session']).toMatchObject({
      partitionScope: 'profile',
      url: 'https://live.douyin.com/410422114701'
    })
  })

  it('removes the current session browser when its browser tab closes', () => {
    $activeSessionId.set('session-1')
    openBrowserRail('example.com')

    expect(closeCurrentBrowserSession()).toBe(true)
    expect($browserCurrentSessionHasBrowser.get()).toBe(false)
    expect($browserSessionRegistry.get()['session-1']).toBeUndefined()
  })
})

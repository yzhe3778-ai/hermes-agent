import type { DouyinLeadConfig, DouyinLeadHealth } from '@hermes/shared'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { DouyinLeadAgentView } from './index'

const getHealth = vi.fn()
const getConfig = vi.fn()
const listJobs = vi.fn()
const startJob = vi.fn()
const ensureProfile = vi.fn()
const onLaunchAgent = vi.fn()

const health: DouyinLeadHealth = {
  checks: {
    agentProfile: {
      code: 'AGENT_PROFILE_MISSING',
      message: '抖音获客 Agent profile 将在桌面端首次启动时创建。',
      state: 'degraded'
    },
    collector: {
      code: 'COLLECTOR_UNAVAILABLE',
      message: '尚未配置 MediaCrawler sidecar。',
      state: 'degraded'
    },
    database: { code: 'DATABASE_READY', message: '业务数据库可读写。', state: 'ready' },
    knowledgeBase: { code: 'KNOWLEDGE_READY', message: '知识库中已有可引用内容。', state: 'ready' },
    license: {
      code: 'POC_ONLY',
      message: 'MediaCrawler 当前仅允许内部 POC 小样本。',
      state: 'degraded'
    },
    operatorBrowser: {
      code: 'OPERATOR_BROWSER_UNAVAILABLE',
      message: '等待 Hermes 内置浏览器附加 douyin-operator 登录态。',
      state: 'degraded'
    },
    runner: { code: 'RUNNER_READY', message: '本地 Hermes backend 正在运行。', state: 'ready' }
  },
  overall: 'degraded',
  version: '0.1.0'
}

const config: DouyinLeadConfig = {
  agentProfileId: 'douyin-lead-agent',
  collectorConfigured: false,
  collectorOrigin: null,
  commercialAuthorizationRef: null,
  commercialUseAuthorized: false,
  operatorProfileId: 'douyin-operator',
  pocLimits: { commentsPerWork: 20, works: 3 }
}

function renderView() {
  const client = { getConfig, getHealth, listJobs, startJob }

  return render(
    <DouyinLeadAgentView
      client={client}
      cwd="/workspaces/hermes"
      ensureProfile={ensureProfile}
      onLaunchAgent={onLaunchAgent}
    />
  )
}

function expectReadiness(label: string, value: string) {
  const card = screen.getByText(label).closest('article')

  expect(card).not.toBeNull()
  expect(within(card as HTMLElement).getByText(value)).toBeTruthy()
}

beforeEach(() => {
  getHealth.mockResolvedValue(health)
  getConfig.mockResolvedValue(config)
  listJobs.mockResolvedValue({ items: [], nextCursor: null })
  ensureProfile.mockResolvedValue({ created: true, profileId: 'douyin-lead-agent' })
  onLaunchAgent.mockResolvedValue(true)
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('DouyinLeadAgentView', () => {
  it('shows critical readiness and remains read-only when the page opens', async () => {
    renderView()

    expect(await screen.findByText('MediaCrawler')).toBeTruthy()
    expectReadiness('MediaCrawler', '未连接')
    expectReadiness('抖音登录态', '未登录')
    expectReadiness('回复知识库', '已就绪')
    expectReadiness('使用范围', '仅 POC')
    expect(screen.getByText(/最多 3 个作品，每个作品 20 条评论/)).toBeTruthy()
    expect(screen.getByText('还没有采集任务')).toBeTruthy()
    expect(screen.getByText('还没有候选线索')).toBeTruthy()
    expect(screen.getByText('尚未附加直播间')).toBeTruthy()
    expect(screen.getByText('没有待审核回复')).toBeTruthy()

    expect(getHealth).toHaveBeenCalledTimes(1)
    expect(getConfig).toHaveBeenCalledTimes(1)
    expect(listJobs).toHaveBeenCalledWith({ limit: 20 })
    expect(startJob).not.toHaveBeenCalled()
    expect(ensureProfile).not.toHaveBeenCalled()
    expect(onLaunchAgent).not.toHaveBeenCalled()
  })

  it('refreshes read-only state only after the operator asks', async () => {
    renderView()
    await screen.findByText('MediaCrawler')

    fireEvent.click(screen.getByRole('button', { name: '刷新状态' }))

    await waitFor(() => expect(getHealth).toHaveBeenCalledTimes(2))
    expect(getConfig).toHaveBeenCalledTimes(2)
    expect(listJobs).toHaveBeenCalledTimes(2)
    expect(startJob).not.toHaveBeenCalled()
  })

  it('creates the dedicated profile and opens Agent only after an explicit click', async () => {
    renderView()
    await screen.findByText('MediaCrawler')

    fireEvent.click(screen.getByRole('button', { name: '打开 Agent' }))

    await waitFor(() => expect(ensureProfile).toHaveBeenCalledTimes(1))
    expect(onLaunchAgent).toHaveBeenCalledWith({
      cwd: '/workspaces/hermes',
      profileId: 'douyin-lead-agent',
      prompt: expect.stringContaining('只做分析和草稿')
    })
    expect(startJob).not.toHaveBeenCalled()
  })
})

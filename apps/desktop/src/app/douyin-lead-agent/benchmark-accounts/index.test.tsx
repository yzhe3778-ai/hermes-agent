import type { BenchmarkAccountDetail } from '@hermes/shared'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { BenchmarkAccountsPage, type BenchmarkAccountsClient } from '.'

const detail: BenchmarkAccountDetail = {
  account: {
    createdAt: '2026-07-25T02:50:00Z',
    displayName: '公开 creator 验收样本',
    id: 'benchmark-1',
    lastErrorCode: null,
    lastErrorMessage: null,
    platform: 'douyin',
    platformAccountId: 'MS4wLjABAAAA_example',
    profileUrl: 'https://www.douyin.com/user/MS4wLjABAAAA_example',
    researchStatus: 'partial',
    updatedAt: '2026-07-25T02:56:19Z',
    workspaceId: 'local-default'
  },
  capability: {
    code: 'BENCHMARK_CREATOR_READY',
    message: '采集器支持公开创作者研究。',
    supported: true
  },
  items: [
    {
      benchmarkSnapshotId: 'snapshot-1',
      collectCount: 9,
      commentCount: 20,
      contentItemId: null,
      createdAt: '2026-07-25T02:56:19Z',
      diggCount: 101,
      id: 'item-1',
      platformItemId: 'work-1',
      publishedAt: '2026-07-24T08:00:00Z',
      shareCount: 5,
      title: '木门怎么选',
      url: 'https://www.douyin.com/video/work-1',
      workspaceId: 'local-default'
    }
  ],
  latestSnapshot: {
    awemeCount: null,
    benchmarkAccountId: 'benchmark-1',
    capabilityCode: 'BENCHMARK_CREATOR_READY',
    commentsCollected: 58,
    completedAt: '2026-07-25T02:56:19Z',
    coverage: {
      commentCapacity: 60,
      commentsPerWork: 20,
      completenessRate: 0.75,
      missingFieldCount: 4,
      worksLimit: 3
    },
    createdAt: '2026-07-25T02:50:00Z',
    dataAsOf: '2026-07-25T02:56:19.944019+00:00',
    errorCode: null,
    errorMessage: null,
    followerCount: null,
    followingCount: null,
    id: 'snapshot-1',
    source: 'mediacrawler',
    startedAt: '2026-07-25T02:50:00Z',
    status: 'partial',
    summary: {},
    totalFavorited: null,
    updatedAt: '2026-07-25T02:56:19Z',
    worksCollected: 3,
    workspaceId: 'local-default'
  },
  representativeComments: [{ text: '想了解环保等级' }],
  summaryDraft: {
    confidence: 0.75,
    narrative: '基于 3 条公开作品和 58 条公开评论整理的研究摘要草稿。'
  }
}

function renderPage() {
  const client: BenchmarkAccountsClient = {
    createBenchmarkAccount: vi.fn(),
    getBenchmarkAccount: vi.fn().mockResolvedValue(detail),
    listBenchmarkAccounts: vi.fn().mockResolvedValue({
      items: [detail.account],
      nextCursor: null
    }),
    startBenchmarkResearch: vi.fn()
  }
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } }
  })

  render(
    <BrowserRouter>
      <QueryClientProvider client={queryClient}>
        <BenchmarkAccountsPage client={client} />
      </QueryClientProvider>
    </BrowserRouter>
  )
}

afterEach(cleanup)

describe('BenchmarkAccountsPage', () => {
  it('shows bounded coverage and incomplete data honestly', async () => {
    renderPage()

    expect(await screen.findByText('3 / 上限 3')).toBeTruthy()
    expect(screen.getByText('58 / 上限 60')).toBeTruthy()
    expect(screen.getByText('75% · 缺 4 项')).toBeTruthy()
    expect(screen.getAllByText('部分数据').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/点赞 101 · 评论 20 · 分享 5 · 收藏 9/)).toBeTruthy()
    expect(screen.queryByText('2026-07-25T02:56:19.944019+00:00')).toBeNull()
  })
})

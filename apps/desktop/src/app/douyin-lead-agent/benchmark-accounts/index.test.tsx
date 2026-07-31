import type { BenchmarkAccountDetail } from '@hermes/shared'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { BenchmarkAccountsPage, type BenchmarkAccountsClient } from '.'

const detail: BenchmarkAccountDetail = {
  account: {
    archivedAt: null,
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
  comments: [{ authorLabel: '用户 A', platformItemId: 'work-1', publishedAt: '2026-07-25T02:00:00Z', text: '想了解环保等级' }],
  items: [
    {
      benchmarkSnapshotId: 'snapshot-1',
      collectCount: 9,
      coverUrl: 'https://cover.example/preview.jpeg',
      commentCount: 20,
      contentItemId: null,
      createdAt: '2026-07-25T02:56:19Z',
      diggCount: 101,
      downloadUrl: 'https://download.example/video.mp4',
      id: 'item-1',
      platformItemId: 'work-1',
      playCount: 12000,
      publishedAt: '2026-07-24T08:00:00Z',
      shareCount: 5,
      isViral: true,
      viralReason: '账号相对爆款：播放量前 10% 或中位数 3 倍',
      source: 'tikhub',
      dataAsOf: '2026-07-25T02:56:19Z',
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
    deleteBenchmarkAccount: vi.fn(),
    getBenchmarkAccount: vi.fn().mockResolvedValue(detail),
    listBenchmarkAccounts: vi.fn().mockResolvedValue({
      items: [detail.account],
      nextCursor: null
    }),
    setBenchmarkAccountArchived: vi.fn(),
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
  it('shows the benchmark work library with public metrics and explicit partial data', async () => {
    renderPage()

    expect((await screen.findAllByText('木门怎么选')).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('公开 creator 验收样本').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('部分数据').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('作品库')).toBeTruthy()
    expect(screen.getByText('评论洞察')).toBeTruthy()
    expect(screen.getByText('账号打法')).toBeTruthy()
    expect(screen.getByText('总播放量')).toBeTruthy()
    expect(screen.getAllByText('1.2万').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('木门怎么选').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('爆款').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByAltText('视频封面')[0].getAttribute('src')).toBe('https://cover.example/preview.jpeg')
    expect(screen.queryByText('2026-07-25T02:56:19.944019+00:00')).toBeNull()

    fireEvent.click(screen.getAllByText('木门怎么选')[0])
    expect(screen.getByText('可下载')).toBeTruthy()
    expect(screen.getByText('热门评论')).toBeTruthy()
    expect(screen.getByText(/用户 A ·/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: '收起账号列表' }))
    expect(screen.getByRole('button', { name: '展开账号列表' })).toBeTruthy()
  })
})

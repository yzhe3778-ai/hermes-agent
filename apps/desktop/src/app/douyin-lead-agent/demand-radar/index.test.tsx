import type { DemandRadar } from '@hermes/shared'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { DemandRadarPage } from '.'

const radar: DemandRadar = {
  availableComparisons: [
    {
      comparisonKey: 'cohort-1',
      eligibleRunCount: 2,
      label: '木门 装修',
      latestAt: '2026-07-24T08:00:00Z',
      taxonomyVersion: 'demand-v1'
    }
  ],
  comparisonKey: 'cohort-1',
  excludedRuns: [
    {
      analysisRunId: 'run-partial',
      collectionJobId: 'job-partial',
      coverage: 0.5,
      dataAsOf: '2026-07-23T08:00:00Z',
      reason: 'partial_analysis',
      status: 'partial'
    }
  ],
  includedRuns: [
    {
      analysisRunId: 'run-1',
      analyzedCount: 10,
      collectionJobId: 'job-1',
      coverage: 1,
      dataAsOf: '2026-07-23T08:00:00Z',
      inputCount: 10,
      label: '木门 装修',
      partial: false,
      status: 'completed'
    },
    {
      analysisRunId: 'run-2',
      analyzedCount: 20,
      collectionJobId: 'job-2',
      coverage: 1,
      dataAsOf: '2026-07-24T08:00:00Z',
      inputCount: 20,
      label: '木门 装修',
      partial: false,
      status: 'completed'
    }
  ],
  taxonomyVersion: 'demand-v1',
  topics: [
    {
      change: { supportCountDelta: 1, supportRateDelta: -0.1 },
      clusterKey: 'budget_inquiry',
      latest: {
        analysisRunId: 'run-2',
        averageConfidence: 0.82,
        collectionJobId: 'job-2',
        coverage: 1,
        dataAsOf: '2026-07-24T08:00:00Z',
        partial: false,
        supportCount: 3,
        supportRate: 0.15
      },
      name: '预算询价',
      representativeEvidence: [
        {
          authorId: null,
          authorLabel: '公开用户',
          contentItem: {
            authorId: null,
            authorLabel: '公开作者',
            id: 'work-1',
            platformItemId: null,
            publishedAt: null,
            title: '木门怎么选',
            url: 'https://www.douyin.com/video/1'
          },
          id: 'comment-1',
          platformCommentId: null,
          publishedAt: null,
          text: '预算三万元，想问哪款合适。'
        }
      ],
      series: [
        {
          analysisRunId: 'run-1',
          averageConfidence: 0.8,
          collectionJobId: 'job-1',
          coverage: 1,
          dataAsOf: '2026-07-23T08:00:00Z',
          partial: false,
          supportCount: 2,
          supportRate: 0.25
        },
        {
          analysisRunId: 'run-2',
          averageConfidence: 0.82,
          collectionJobId: 'job-2',
          coverage: 1,
          dataAsOf: '2026-07-24T08:00:00Z',
          partial: false,
          supportCount: 3,
          supportRate: 0.15
        }
      ],
      summary: '3 条公开评论支持该需求主题。'
    }
  ]
}

function renderRadar(getDemandRadar = vi.fn().mockResolvedValue(radar)) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

  return {
    getDemandRadar,
    ...render(
      <BrowserRouter>
        <QueryClientProvider client={queryClient}>
          <DemandRadarPage client={{ getDemandRadar }} />
        </QueryClientProvider>
      </BrowserRouter>
    )
  }
}

afterEach(() => cleanup())

describe('DemandRadarPage', () => {
  it('shows count and rate changes independently with traceable evidence', async () => {
    renderRadar()

    expect(await screen.findByRole('heading', { name: '预算询价' })).toBeTruthy()
    expect(screen.getByText('数量：增加 1')).toBeTruthy()
    expect(screen.getByText('比例：减少 10.0 个百分点')).toBeTruthy()
    expect(screen.getByText('预算三万元，想问哪款合适。')).toBeTruthy()
    expect(screen.getByRole('link', { name: '木门怎么选' }).getAttribute('href')).toBe('https://www.douyin.com/video/1')
    expect(screen.getByText(/1 个批次未进入默认趋势/)).toBeTruthy()
    expect(screen.getByText(/部分分析 · 覆盖 50%/)).toBeTruthy()
  })

  it('only includes partial runs after an explicit user toggle', async () => {
    const getDemandRadar = vi.fn().mockResolvedValue(radar)
    renderRadar(getDemandRadar)

    await screen.findByRole('heading', { name: '预算询价' })
    fireEvent.click(screen.getByRole('checkbox'))

    await waitFor(() =>
      expect(getDemandRadar).toHaveBeenLastCalledWith({
        comparisonKey: 'cohort-1',
        includePartial: true,
        limit: 8
      })
    )
  })

  it('renders an honest empty state without starting any action', async () => {
    renderRadar(
      vi.fn().mockResolvedValue({
        availableComparisons: [],
        comparisonKey: null,
        excludedRuns: [],
        includedRuns: [],
        taxonomyVersion: null,
        topics: []
      })
    )

    expect(await screen.findByText('还没有可比较的完整分析批次')).toBeTruthy()
    expect(screen.getByText(/页面打开不会启动采集或分析/)).toBeTruthy()
  })
})

import type { DemandRadar } from '@hermes/shared'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { DemandRadarPage } from '.'

const radar: DemandRadar = {
  aiBrief: {
    analysisRunId: 'run-2',
    createdAt: '2026-07-24T08:01:00Z',
    errorMessage: null,
    id: 'brief-1',
    modelRef: 'deterministic/v1',
    payload: {
      claims: [{ evidenceIds: ['comment-1'], statement: '预算询价是当前最强的公开需求信号。' }],
      contentOpportunity: '用预算区间和选购步骤回答常见疑问。',
      strongestTopic: '预算询价',
      summary: '当前样本显示，用户主要在询问装修预算和产品选择。'
    },
    promptVersion: 'demand-radar-brief-v1',
    stale: false,
    status: 'generated',
    updatedAt: '2026-07-24T08:01:00Z'
  },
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
  dataQuality: {
    analyzedCount: 30,
    coverage: 1,
    failedCount: 0,
    inputCount: 30,
    issues: [],
    level: 'stable',
    sourceWorkCount: 3
  },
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
  overview: {
    dataAsOf: '2026-07-24T08:00:00Z',
    fastestGrowingTopic: '预算询价',
    includedRunCount: 2,
    qualifiedCommentCount: 3,
    strongestTopic: '预算询价',
    topicCount: 1
  },
  researchProject: null,
  researchProjects: [],
  taxonomyVersion: 'demand-v1',
  topics: [
    {
      change: { supportCountDelta: 1, supportRateDelta: -0.1 },
      clusterKey: 'budget_inquiry',
      contentOpportunity: '用预算区间和选购步骤回答常见疑问。',
      decisionStage: '预算询价',
      highIntentCount: 2,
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
      latestAt: '2026-07-24T08:00:00Z',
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
      sourceKinds: ['关键词搜索'],
      sourceWorkCount: 3,
      summary: '3 条公开评论支持该需求主题。',
      urgencyRate: 0.33
    }
  ]
}

function renderRadar(getDemandRadar = vi.fn().mockResolvedValue(radar)) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const createResearchProject = vi.fn()
  const regenerateDemandBrief = vi.fn().mockResolvedValue(radar.aiBrief)

  return {
    getDemandRadar,
    ...render(
      <BrowserRouter>
        <QueryClientProvider client={queryClient}>
          <DemandRadarPage client={{ createResearchProject, getDemandRadar, regenerateDemandBrief }} />
        </QueryClientProvider>
      </BrowserRouter>
    )
  }
}

afterEach(() => cleanup())

describe('DemandRadarPage', () => {
  it('renders a traceable brief and opportunity table', async () => {
    renderRadar()

    expect(await screen.findByRole('heading', { name: 'AI 市场简报' })).toBeTruthy()
    expect(screen.getByText('预算询价是当前最强的公开需求信号。')).toBeTruthy()
    expect(screen.getByRole('button', { name: '预算询价' })).toBeTruthy()
    expect(screen.getByText(/1 个批次未进入默认趋势/)).toBeTruthy()

    expect(screen.getAllByText('用预算区间和选购步骤回答常见疑问。')).toHaveLength(2)
  })

  it('only includes partial runs after an explicit user toggle', async () => {
    const getDemandRadar = vi.fn().mockResolvedValue(radar)
    renderRadar(getDemandRadar)

    await screen.findByRole('heading', { name: 'AI 市场简报' })
    fireEvent.click(screen.getByRole('checkbox'))

    await waitFor(() =>
      expect(getDemandRadar).toHaveBeenLastCalledWith({
        comparisonKey: 'cohort-1',
        includePartial: true,
        limit: 8,
        researchProjectId: undefined
      })
    )
  })

  it('renders an honest empty state without starting any action', async () => {
    renderRadar(
      vi.fn().mockResolvedValue({
        aiBrief: null,
        availableComparisons: [],
        comparisonKey: null,
        dataQuality: { analyzedCount: 0, coverage: 0, failedCount: 0, inputCount: 0, issues: [], level: 'directional', sourceWorkCount: 0 },
        excludedRuns: [],
        includedRuns: [],
        overview: { dataAsOf: null, fastestGrowingTopic: null, includedRunCount: 0, qualifiedCommentCount: 0, strongestTopic: null, topicCount: 0 },
        researchProject: null,
        researchProjects: [],
        taxonomyVersion: null,
        topics: []
      })
    )

    expect(await screen.findByText('还没有可比较的完整分析批次')).toBeTruthy()
    expect(screen.getByText(/页面只读取已有公开证据/)).toBeTruthy()
  })
})

import type { CommentEvidence, LeadDetail } from '@hermes/shared'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { LeadTable } from './lead-table'

afterEach(() => cleanup())

describe('LeadTable', () => {
  it('renders explainable public evidence without exposing raw local paths', () => {
    const evidence: CommentEvidence & { rawRef: string } = {
      authorId: 'author-1',
      authorLabel: '准备装修的小林',
      contentItem: {
        authorId: 'creator-1',
        authorLabel: '木门工厂老周',
        id: 'work-1',
        platformItemId: '7420001',
        publishedAt: '2026-07-18T07:40:00+08:00',
        title: '全屋木门怎么选',
        url: 'https://www.douyin.com/video/7420001'
      },
      id: 'comment-1',
      platformCommentId: 'comment-platform-1',
      publishedAt: '2026-07-18T08:00:00+08:00',
      rawRef: '/Users/private/douyin-lead/raw/job-1/records.jsonl',
      text: '最近在装修，想找能做全屋定制的厂家，预算两万左右。'
    }

    const detail: LeadDetail = {
      drafts: [],
      evidence,
      lead: {
        createdAt: '2026-07-18T08:10:00+08:00',
        id: 'lead-1',
        intentLabels: ['明确需求', '有预算'],
        intentScore: 86,
        rationale: '用户主动说明装修场景、产品范围和预算。',
        riskLabels: ['价格需人工确认'],
        sourceId: 'comment-1',
        sourceKind: 'comment',
        status: 'candidate',
        updatedAt: '2026-07-18T08:10:00+08:00',
        workspaceId: 'local-default'
      }
    }

    render(<LeadTable leads={[detail]} loading={false} />)

    expect(screen.getByText(evidence.text)).toBeTruthy()
    expect(screen.getByText('准备装修的小林')).toBeTruthy()
    expect(screen.getByText('86')).toBeTruthy()
    expect(screen.getByText('用户主动说明装修场景、产品范围和预算。')).toBeTruthy()
    expect(screen.getByText('价格需人工确认')).toBeTruthy()
    expect(screen.getByText('2026-07-18 08:10')).toBeTruthy()
    expect(screen.getByRole('link', { name: '查看来源作品' }).getAttribute('href')).toBe(
      'https://www.douyin.com/video/7420001'
    )
    expect(screen.queryByText(evidence.rawRef)).toBeNull()
  })

  it('shows a clear empty state before scoring creates any leads', () => {
    render(<LeadTable leads={[]} loading={false} />)

    expect(screen.getByText('还没有候选线索')).toBeTruthy()
    expect(screen.getByText('采集完成不代表线索评分已经完成。')).toBeTruthy()
  })
})

import type { LeadDetail, ReplyActionStatus, ReplyDraftStatus } from '@hermes/shared'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ReplyReview, WORKFLOW_STATUS_LABELS } from './reply-review'

const detail: LeadDetail = {
  drafts: [
    {
      createdAt: '2026-07-18T08:05:00Z',
      id: 'draft-1',
      knowledgeRefs: [{ id: 'kb-1', label: '产品说明.md', version: 'sha256:knowledge-v1' }],
      leadId: 'lead-1',
      modelRef: 'fake/model',
      policyFindings: ['operator_edited_requires_grounding_review'],
      status: 'needs_review',
      text: '可以先说说您更关注材质、隔音还是预算。',
      textSha256: 'hash-v1',
      updatedAt: '2026-07-18T08:05:00Z'
    }
  ],
  evidence: {
    authorId: 'viewer-hash',
    authorLabel: '准备装修的小林',
    contentItem: {
      authorId: 'creator-hash',
      authorLabel: '木门工厂老周',
      id: 'content-1',
      platformItemId: '7420001',
      publishedAt: '2026-07-18T07:00:00Z',
      title: '全屋木门怎么选',
      url: 'https://www.douyin.com/video/7420001'
    },
    id: 'comment-1',
    platformCommentId: 'comment-platform-1',
    publishedAt: '2026-07-18T08:00:00Z',
    text: '最近在装修，想了解木门报价。'
  },
  lead: {
    createdAt: '2026-07-18T08:01:00Z',
    id: 'lead-1',
    intentLabels: ['explicit_need'],
    intentScore: 84,
    rationale: '用户明确表达装修需求并询问报价。',
    riskLabels: [],
    sourceId: 'comment-1',
    sourceKind: 'comment',
    status: 'qualified',
    updatedAt: '2026-07-18T08:01:00Z',
    workspaceId: 'local-default'
  }
}

afterEach(cleanup)

describe('ReplyReview', () => {
  it('uses distinct labels for content-review and external-action states', () => {
    const statuses: Array<ReplyDraftStatus | ReplyActionStatus> = [
      'generated',
      'needs_review',
      'approved',
      'rejected',
      'dispatched',
      'verified'
    ]
    const labels = statuses.map(status => WORKFLOW_STATUS_LABELS[status])

    expect(new Set(labels).size).toBe(statuses.length)
    expect(labels).toEqual(['已生成', '待内容审核', '内容已批准', '内容已拒绝', '已发出待核验', '平台已核验'])
  })

  it('renders evidence, knowledge versions and policy findings without a send action', () => {
    const onApprove = vi.fn(async () => undefined)

    render(
      <ReplyReview
        busyDraftId={null}
        leads={[detail]}
        loading={false}
        onApprove={onApprove}
        onReject={vi.fn()}
        onRevise={vi.fn()}
      />
    )

    expect(screen.getByText('最近在装修，想了解木门报价。')).toBeTruthy()
    expect(screen.getByText('用户明确表达装修需求并询问报价。')).toBeTruthy()
    expect(screen.getByRole('link', { name: '查看来源作品' }).getAttribute('href')).toBe(
      'https://www.douyin.com/video/7420001'
    )
    expect(screen.getByText('产品说明.md')).toBeTruthy()
    expect(screen.getByText('knowledge-v1')).toBeTruthy()
    expect(screen.getByText('operator_edited_requires_grounding_review')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /发送/ })).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: '批准文案' }))
    expect(onApprove).toHaveBeenCalledWith('draft-1')
  })

  it('requires edited text to be saved as a new review revision before approval', () => {
    const onApprove = vi.fn()
    const onRevise = vi.fn(async () => undefined)

    render(
      <ReplyReview
        busyDraftId={null}
        leads={[detail]}
        loading={false}
        onApprove={onApprove}
        onReject={vi.fn()}
        onRevise={onRevise}
      />
    )

    const editor = screen.getByLabelText('回复草稿 draft-1')
    fireEvent.change(editor, { target: { value: '可以先告诉我空间、预算和隔音需求。' } })

    expect((screen.getByRole('button', { name: '批准文案' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: '保存为新版本' }))
    expect(onRevise).toHaveBeenCalledWith('draft-1', '可以先告诉我空间、预算和隔音需求。')
    expect(onApprove).not.toHaveBeenCalled()
  })

  it('shows generated content as non-sendable and does not expose review actions', () => {
    const generated: LeadDetail = {
      ...detail,
      drafts: [{ ...detail.drafts[0], id: 'draft-generated', status: 'generated' }]
    }

    render(
      <ReplyReview
        busyDraftId={null}
        leads={[generated]}
        loading={false}
        onApprove={vi.fn()}
        onReject={vi.fn()}
        onRevise={vi.fn()}
      />
    )

    expect(screen.getByText('已生成')).toBeTruthy()
    expect(screen.queryByRole('button', { name: '批准文案' })).toBeNull()
    expect(screen.queryByRole('button', { name: '拒绝文案' })).toBeNull()
    expect(screen.queryByRole('button', { name: /发送/ })).toBeNull()
  })
})

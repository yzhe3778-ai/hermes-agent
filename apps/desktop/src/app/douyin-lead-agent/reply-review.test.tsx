import type { LeadDetail, ReplyActionResult, ReplyActionStatus, ReplyDraftStatus } from '@hermes/shared'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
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

const actionResult: ReplyActionResult = {
  action: {
    actionId: 'action-1',
    approvalExpiresAt: null,
    approvalId: null,
    createdAt: '2026-07-18T08:06:00Z',
    draftId: 'draft-1',
    idempotencyKey: 'idempotency-hash',
    replySha256: 'hash-v1',
    runId: 'draft-1',
    snapshotVersion: null,
    status: 'pending_approval',
    targetCommentId: 'comment-platform-1',
    targetFingerprint: 'target-fingerprint',
    targetUrl: 'https://www.douyin.com/video/7420001',
    taskId: 'lead-1',
    updatedAt: '2026-07-18T08:06:00Z',
    verification: null
  },
  auditEvents: [
    {
      action: 'reply_draft.content_approved',
      actor: 'current-user',
      createdAt: '2026-07-18T08:05:30Z',
      id: 'audit-1',
      result: 'approved',
      target: 'draft-1'
    },
    {
      action: 'reply_action.prepared',
      actor: 'system',
      createdAt: '2026-07-18T08:06:00Z',
      id: 'audit-2',
      result: 'pending_approval',
      target: 'action-1'
    }
  ]
}

const handlers = {
  onApprove: vi.fn(),
  onExecuteAction: vi.fn(),
  onPrepareAction: vi.fn(),
  onReject: vi.fn(),
  onRequestActionApproval: vi.fn(),
  onRevise: vi.fn(),
  onVerifyAction: vi.fn()
}

function renderReview({
  actions = [],
  browserReady = false,
  leads = [detail]
}: {
  actions?: ReplyActionResult[]
  browserReady?: boolean
  leads?: LeadDetail[]
} = {}) {
  return render(
    <ReplyReview
      actions={actions}
      busyActionKey={null}
      busyDraftId={null}
      leads={leads}
      loading={false}
      operatorBrowserReady={browserReady}
      {...handlers}
    />
  )
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  vi.useRealTimers()
})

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
    renderReview()

    expect(screen.getAllByText('最近在装修，想了解木门报价。')).toHaveLength(2)
    expect(screen.getByText('用户明确表达装修需求并询问报价。')).toBeTruthy()
    expect(screen.getByRole('link', { name: '查看来源作品' }).getAttribute('href')).toBe(
      'https://www.douyin.com/video/7420001'
    )
    expect(screen.getByText('产品说明.md')).toBeTruthy()
    expect(screen.getByText('knowledge-v1')).toBeTruthy()
    expect(screen.getByText('operator_edited_requires_grounding_review')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /发送/ })).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: '批准文案' }))
    expect(handlers.onApprove).toHaveBeenCalledWith('draft-1')
  })

  it('requires edited text to be saved as a new review revision before approval', () => {
    renderReview()

    const editor = screen.getByLabelText('回复草稿 draft-1')
    fireEvent.change(editor, { target: { value: '可以先告诉我空间、预算和隔音需求。' } })

    expect((screen.getByRole('button', { name: '批准文案' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: '保存为新版本' }))
    expect(handlers.onRevise).toHaveBeenCalledWith('draft-1', '可以先告诉我空间、预算和隔音需求。')
    expect(handlers.onApprove).not.toHaveBeenCalled()
  })

  it('shows generated content as non-sendable and does not expose review actions', () => {
    const generated: LeadDetail = {
      ...detail,
      drafts: [{ ...detail.drafts[0], id: 'draft-generated', status: 'generated' }]
    }

    renderReview({ leads: [generated] })

    expect(screen.getAllByText('已生成')).toHaveLength(2)
    expect(screen.queryByRole('button', { name: '批准文案' })).toBeNull()
    expect(screen.queryByRole('button', { name: '拒绝文案' })).toBeNull()
    expect(screen.queryByRole('button', { name: /发送/ })).toBeNull()
  })

  it('keeps content approval, action creation and external approval as separate explicit steps', () => {
    const approvedDetail: LeadDetail = {
      ...detail,
      drafts: [{ ...detail.drafts[0], status: 'approved' }]
    }

    const view = renderReview({ leads: [approvedDetail] })

    fireEvent.click(screen.getByRole('button', { name: '创建外部回复动作' }))
    expect(handlers.onPrepareAction).toHaveBeenCalledWith('draft-1')
    expect(handlers.onRequestActionApproval).not.toHaveBeenCalled()
    expect(handlers.onExecuteAction).not.toHaveBeenCalled()

    view.rerender(
      <ReplyReview
        actions={[actionResult]}
        busyActionKey={null}
        busyDraftId={null}
        leads={[approvedDetail]}
        loading={false}
        operatorBrowserReady
        {...handlers}
      />
    )

    expect((screen.getByLabelText('回复草稿 draft-1') as HTMLTextAreaElement).disabled).toBe(true)
    expect(screen.getByText('外部动作已绑定此草稿版本，文本已冻结。')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '批准本次外部回复（5 分钟）' }))
    expect(handlers.onRequestActionApproval).toHaveBeenCalledWith('action-1')
    expect(handlers.onExecuteAction).not.toHaveBeenCalled()
  })

  it('enables one-shot execution only with a current approval and a ready bound browser target', () => {
    const approvedDetail: LeadDetail = {
      ...detail,
      drafts: [{ ...detail.drafts[0], status: 'approved' }]
    }

    const approvedAction: ReplyActionResult = {
      ...actionResult,
      action: {
        ...actionResult.action,
        approvalExpiresAt: '2099-07-18T08:12:00Z',
        approvalId: 'approval-1',
        status: 'approved'
      }
    }

    const view = renderReview({ actions: [approvedAction], leads: [approvedDetail] })
    const execute = screen.getByRole('button', { name: '核对目标并发送一次' }) as HTMLButtonElement

    expect(execute.disabled).toBe(true)
    expect(screen.getByText('浏览器未就绪')).toBeTruthy()

    view.rerender(
      <ReplyReview
        actions={[
          {
            ...approvedAction,
            action: { ...approvedAction.action, targetCommentId: null }
          }
        ]}
        busyActionKey={null}
        busyDraftId={null}
        leads={[approvedDetail]}
        loading={false}
        operatorBrowserReady
        {...handlers}
      />
    )

    expect((screen.getByRole('button', { name: '核对目标并发送一次' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText('目标绑定缺失')).toBeTruthy()

    view.rerender(
      <ReplyReview
        actions={[approvedAction]}
        busyActionKey={null}
        busyDraftId={null}
        leads={[approvedDetail]}
        loading={false}
        operatorBrowserReady
        {...handlers}
      />
    )

    const readyExecute = screen.getByRole('button', { name: '核对目标并发送一次' }) as HTMLButtonElement
    expect(readyExecute.disabled).toBe(false)
    fireEvent.click(readyExecute)
    expect(handlers.onExecuteAction).toHaveBeenCalledWith('action-1')
  })

  it('keeps an expired approval non-executable and requires a fresh approval', () => {
    const approvedDetail: LeadDetail = {
      ...detail,
      drafts: [{ ...detail.drafts[0], status: 'approved' }]
    }

    const expired: ReplyActionResult = {
      ...actionResult,
      action: {
        ...actionResult.action,
        approvalExpiresAt: '2020-01-01T00:00:00Z',
        approvalId: 'approval-expired',
        status: 'approved'
      }
    }

    renderReview({ actions: [expired], browserReady: true, leads: [approvedDetail] })

    expect((screen.getByRole('button', { name: '核对目标并发送一次' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText('外部动作审批已过期')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '重新批准本次外部回复（5 分钟）' }))
    expect(handlers.onRequestActionApproval).toHaveBeenCalledWith('action-1')
    expect(handlers.onExecuteAction).not.toHaveBeenCalled()
  })

  it('disables execution when a visible approval expires without requiring a manual refresh', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-07-18T08:11:59.500Z'))

    const approvedDetail: LeadDetail = {
      ...detail,
      drafts: [{ ...detail.drafts[0], status: 'approved' }]
    }

    const expiring: ReplyActionResult = {
      ...actionResult,
      action: {
        ...actionResult.action,
        approvalExpiresAt: '2026-07-18T08:12:00Z',
        approvalId: 'approval-expiring',
        status: 'approved'
      }
    }

    renderReview({ actions: [expiring], browserReady: true, leads: [approvedDetail] })
    expect((screen.getByRole('button', { name: '核对目标并发送一次' }) as HTMLButtonElement).disabled).toBe(false)

    act(() => vi.advanceTimersByTime(600))

    expect((screen.getByRole('button', { name: '核对目标并发送一次' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText('外部动作审批已过期')).toBeTruthy()
  })

  it.each<ReplyActionStatus>(['dispatched', 'verification_failed', 'unknown'])(
    'offers read-only verification and never another execute path for %s',
    status => {
      const approvedDetail: LeadDetail = {
        ...detail,
        drafts: [{ ...detail.drafts[0], status: 'approved' }]
      }

      const result: ReplyActionResult = {
        ...actionResult,
        action: { ...actionResult.action, status }
      }

      renderReview({ actions: [result], browserReady: true, leads: [approvedDetail] })

      expect(screen.queryByRole('button', { name: '核对目标并发送一次' })).toBeNull()
      fireEvent.click(screen.getByRole('button', { name: '只核验，不重发' }))
      expect(handlers.onVerifyAction).toHaveBeenCalledWith('action-1')
      expect(handlers.onExecuteAction).not.toHaveBeenCalled()
      cleanup()
      vi.clearAllMocks()
    }
  )

  it('renders draft review, action approval, target verification, dispatch and platform verification as audit events', () => {
    const approvedDetail: LeadDetail = {
      ...detail,
      drafts: [{ ...detail.drafts[0], status: 'approved' }]
    }

    const verified: ReplyActionResult = {
      action: { ...actionResult.action, status: 'verified' },
      auditEvents: [
        ...actionResult.auditEvents,
        {
          action: 'reply_action.approved',
          actor: 'current-user',
          createdAt: '2026-07-18T08:07:00Z',
          id: 'audit-3',
          result: 'approved',
          target: 'action-1'
        },
        {
          action: 'reply_action.target_verified',
          actor: 'system',
          createdAt: '2026-07-18T08:08:00Z',
          id: 'audit-4',
          result: 'target_verified',
          target: 'action-1'
        },
        {
          action: 'reply_action.dispatch_claimed',
          actor: 'system',
          createdAt: '2026-07-18T08:08:01Z',
          id: 'audit-5',
          result: 'dispatched',
          target: 'action-1'
        },
        {
          action: 'reply_action.verified',
          actor: 'system',
          createdAt: '2026-07-18T08:08:02Z',
          id: 'audit-6',
          result: 'verified',
          target: 'action-1'
        }
      ]
    }

    renderReview({ actions: [verified], browserReady: true, leads: [approvedDetail] })

    const timeline = screen.getByRole('list', { name: '审计时间线 action-1' })
    expect(timeline.textContent).toContain('回复文案已人工批准')
    expect(timeline.textContent).toContain('外部动作已创建')
    expect(timeline.textContent).toContain('外部动作已人工批准')
    expect(timeline.textContent).toContain('发送目标已核对')
    expect(timeline.textContent).toContain('发送动作已派发')
    expect(timeline.textContent).toContain('平台已回读核验')
    expect(timeline.querySelectorAll('time')).toHaveLength(6)
  })
})

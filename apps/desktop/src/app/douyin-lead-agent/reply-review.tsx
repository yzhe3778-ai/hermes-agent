import type {
  AuditEvent,
  CommentEvidence,
  LeadDetail,
  ReplyAction,
  ReplyActionResult,
  ReplyActionStatus,
  ReplyDraft,
  ReplyDraftStatus
} from '@hermes/shared'
import { useEffect, useMemo, useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

type WorkflowStatus = ReplyDraftStatus | ReplyActionStatus

export const WORKFLOW_STATUS_LABELS: Readonly<Record<WorkflowStatus, string>> = {
  approved: '内容已批准',
  dispatched: '已发出待核验',
  generated: '已生成',
  needs_review: '待内容审核',
  pending_approval: '待外部动作审批',
  rejected: '内容已拒绝',
  superseded: '已有新版本',
  target_verified: '发送目标已核对',
  unknown: '发送结果未知',
  verification_failed: '平台核验失败',
  verified: '平台已核验'
}

interface ReplyReviewProps {
  actions: ReplyActionResult[]
  busyActionKey: null | string
  busyDraftId: null | string
  className?: string
  leads: LeadDetail[]
  loading: boolean
  operatorBrowserReady: boolean
  onApprove: (draftId: string) => Promise<void> | void
  onExecuteAction: (actionId: string) => Promise<void> | void
  onPrepareAction: (draftId: string) => Promise<void> | void
  onReject: (draftId: string) => Promise<void> | void
  onRequestActionApproval: (actionId: string) => Promise<void> | void
  onRevise: (draftId: string, text: string) => Promise<void> | void
  onVerifyAction: (actionId: string) => Promise<void> | void
}

function isCommentEvidence(evidence: LeadDetail['evidence']): evidence is CommentEvidence {
  return 'contentItem' in evidence
}

function statusVariant(status: ReplyDraftStatus): 'default' | 'destructive' | 'muted' | 'warn' {
  if (status === 'approved') {
    return 'default'
  }

  if (status === 'rejected') {
    return 'destructive'
  }

  if (status === 'needs_review') {
    return 'warn'
  }

  return 'muted'
}

function versionLabel(version: string): string {
  const value = version.startsWith('sha256:') ? version.slice(7) : version

  return value.length > 12 ? value.slice(0, 12) : value
}

const AUDIT_EVENT_LABELS: Readonly<Record<string, string>> = {
  'reply_action.approved': '外部动作已人工批准',
  'reply_action.dispatch_claimed': '发送动作已派发',
  'reply_action.prepared': '外部动作已创建',
  'reply_action.target_verified': '发送目标已核对',
  'reply_action.unknown': '平台结果仍未知',
  'reply_action.verification_failed': '平台核验失败',
  'reply_action.verified': '平台已回读核验',
  'reply_draft.content_approved': '回复文案已人工批准',
  'reply_draft.content_rejected': '回复文案已拒绝',
  'reply_draft.revised': '回复文案已修订'
}

function actionStatusVariant(status: ReplyActionStatus): 'default' | 'destructive' | 'muted' | 'warn' {
  if (status === 'verified') {
    return 'default'
  }

  if (status === 'verification_failed') {
    return 'destructive'
  }

  if (status === 'pending_approval' || status === 'unknown') {
    return 'warn'
  }

  return 'muted'
}

function formatAuditTime(value: string): string {
  const timestamp = Date.parse(value)

  if (!Number.isFinite(timestamp)) {
    return value
  }

  return new Intl.DateTimeFormat('zh-CN', {
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    month: '2-digit',
    second: '2-digit'
  }).format(timestamp)
}

function isCurrentApproval(action: ReplyAction, now: number): boolean {
  if (!action.approvalId || !action.approvalExpiresAt) {
    return false
  }

  const expiresAt = Date.parse(action.approvalExpiresAt)

  return Number.isFinite(expiresAt) && expiresAt > now
}

function AuditTimeline({ actionId, events }: { actionId: string; events: AuditEvent[] }) {
  if (events.length === 0) {
    return <p className="text-[0.65rem] text-(--ui-text-tertiary)">暂时没有可展示的审计事件。</p>
  }

  return (
    <ol aria-label={`审计时间线 ${actionId}`} className="space-y-2" role="list">
      {events.map(event => (
        <li className="grid grid-cols-[0.45rem_minmax(0,1fr)] gap-2" key={event.id}>
          <span className="mt-1.5 size-1.5 rounded-full bg-(--ui-text-tertiary)" />
          <div className="min-w-0">
            <p className="text-xs text-(--ui-text-secondary)">{AUDIT_EVENT_LABELS[event.action] || event.action}</p>
            <div className="flex flex-wrap gap-x-2 text-[0.65rem] text-(--ui-text-tertiary)">
              <time dateTime={event.createdAt}>{formatAuditTime(event.createdAt)}</time>
              <span>{event.actor}</span>
            </div>
          </div>
        </li>
      ))}
    </ol>
  )
}

function ExternalActionPanel({
  actionResult,
  busy,
  draft,
  onExecute,
  onPrepare,
  onRequestApproval,
  onVerify,
  operatorBrowserReady
}: {
  actionResult?: ReplyActionResult
  busy: boolean
  draft: ReplyDraft
  onExecute: ReplyReviewProps['onExecuteAction']
  onPrepare: ReplyReviewProps['onPrepareAction']
  onRequestApproval: ReplyReviewProps['onRequestActionApproval']
  onVerify: ReplyReviewProps['onVerifyAction']
  operatorBrowserReady: boolean
}) {
  const approvalExpiresAt = actionResult?.action.approvalExpiresAt
  const approvalStatus = actionResult?.action.status
  const [approvalClock, setApprovalClock] = useState(() => Date.now())

  useEffect(() => {
    const expiresAt = approvalExpiresAt ? Date.parse(approvalExpiresAt) : Number.NaN

    if (approvalStatus !== 'approved' || !Number.isFinite(expiresAt) || expiresAt <= approvalClock) {
      return
    }

    const timer = globalThis.setTimeout(
      () => setApprovalClock(Date.now()),
      Math.min(60_000, Math.max(1, expiresAt - approvalClock + 25))
    )

    return () => globalThis.clearTimeout(timer)
  }, [approvalClock, approvalExpiresAt, approvalStatus])

  if (!actionResult) {
    return (
      <section
        aria-label={`外部回复动作 ${draft.id}`}
        className="mt-3 rounded-lg border border-dashed border-(--ui-stroke-tertiary) p-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-xs font-medium text-(--ui-text-secondary)">外部回复动作</p>
            <p className="mt-1 text-[0.65rem] leading-4 text-(--ui-text-tertiary)">
              创建动作只会冻结目标、草稿哈希和幂等键，不会批准或发送。
            </p>
          </div>
          {draft.status === 'approved' && (
            <Button disabled={busy} onClick={() => void onPrepare(draft.id)} size="sm" variant="secondary">
              创建外部回复动作
            </Button>
          )}
        </div>
      </section>
    )
  }

  const { action, auditEvents } = actionResult
  const approvalCurrent = action.status === 'approved' && isCurrentApproval(action, approvalClock)
  const approvalExpired = action.status === 'approved' && Boolean(action.approvalId) && !approvalCurrent

  const targetBound = Boolean(
    action.targetCommentId &&
    action.targetFingerprint &&
    action.targetUrl &&
    action.replySha256 &&
    action.idempotencyKey
  )

  const targetReady = targetBound && operatorBrowserReady
  const canExecute = draft.status === 'approved' && approvalCurrent && targetReady && !busy
  const verifyOnly = ['dispatched', 'unknown', 'verification_failed'].includes(action.status)

  return (
    <section
      aria-label={`外部回复动作 ${draft.id}`}
      className="mt-3 rounded-lg border border-(--ui-stroke-tertiary) bg-(--ui-bg-tertiary) p-3"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={actionStatusVariant(action.status)}>{WORKFLOW_STATUS_LABELS[action.status]}</Badge>
            <code className="text-[0.65rem] text-(--ui-text-tertiary)">{action.actionId}</code>
          </div>
          <a
            className="mt-1 block max-w-xl truncate text-[0.65rem] text-primary hover:underline"
            href={action.targetUrl}
            rel="noreferrer"
            target="_blank"
            title={action.targetUrl}
          >
            {action.targetUrl}
          </a>
        </div>
        <div className="flex flex-wrap gap-1">
          <Badge variant={targetBound ? 'muted' : 'destructive'}>{targetBound ? '目标已绑定' : '目标绑定缺失'}</Badge>
          <Badge variant={operatorBrowserReady ? 'muted' : 'warn'}>
            {operatorBrowserReady ? '浏览器已就绪' : '浏览器未就绪'}
          </Badge>
        </div>
      </div>

      {action.approvalExpiresAt && (
        <p className="mt-2 text-[0.65rem] text-(--ui-text-tertiary)">
          审批截止：<time dateTime={action.approvalExpiresAt}>{formatAuditTime(action.approvalExpiresAt)}</time>
        </p>
      )}
      {approvalExpired && <p className="mt-1 text-xs text-amber-600 dark:text-amber-300">外部动作审批已过期</p>}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {action.status === 'pending_approval' && (
          <Button
            disabled={busy || draft.status !== 'approved'}
            onClick={() => void onRequestApproval(action.actionId)}
            size="sm"
          >
            批准本次外部回复（5 分钟）
          </Button>
        )}
        {action.status === 'approved' && (
          <>
            {approvalExpired && (
              <Button
                disabled={busy || draft.status !== 'approved'}
                onClick={() => void onRequestApproval(action.actionId)}
                size="sm"
                variant="secondary"
              >
                重新批准本次外部回复（5 分钟）
              </Button>
            )}
            <Button disabled={!canExecute} onClick={() => void onExecute(action.actionId)} size="sm">
              核对目标并发送一次
            </Button>
          </>
        )}
        {verifyOnly && (
          <Button
            disabled={busy || !operatorBrowserReady}
            onClick={() => void onVerify(action.actionId)}
            size="sm"
            variant="secondary"
          >
            只核验，不重发
          </Button>
        )}
        {action.status === 'target_verified' && (
          <span className="text-xs text-amber-600 dark:text-amber-300">
            动作已进入发送锁定状态；系统不会再次派发，请刷新或人工检查。
          </span>
        )}
        {action.status === 'verified' && (
          <span className="text-xs text-(--ui-text-secondary)">平台回读已经确认，无需再次操作。</span>
        )}
      </div>

      <div className="mt-3 border-t border-(--ui-stroke-tertiary) pt-3">
        <p className="mb-2 text-[0.65rem] font-medium tracking-wide text-(--ui-text-tertiary)">安全审计时间线</p>
        <AuditTimeline actionId={action.actionId} events={auditEvents} />
      </div>
    </section>
  )
}

function DraftCard({
  busy,
  busyAction,
  detail,
  draft,
  actionResult,
  onApprove,
  onExecuteAction,
  onPrepareAction,
  onReject,
  onRequestActionApproval,
  onRevise,
  onVerifyAction,
  operatorBrowserReady
}: {
  busy: boolean
  busyAction: boolean
  detail: LeadDetail
  draft: ReplyDraft
  actionResult?: ReplyActionResult
  onApprove: ReplyReviewProps['onApprove']
  onExecuteAction: ReplyReviewProps['onExecuteAction']
  onPrepareAction: ReplyReviewProps['onPrepareAction']
  onReject: ReplyReviewProps['onReject']
  onRequestActionApproval: ReplyReviewProps['onRequestActionApproval']
  onRevise: ReplyReviewProps['onRevise']
  onVerifyAction: ReplyReviewProps['onVerifyAction']
  operatorBrowserReady: boolean
}) {
  const [text, setText] = useState(draft.text)
  const changed = text !== draft.text
  const normalizedLength = text.trim().length

  const canRevise =
    !actionResult && draft.status !== 'superseded' && changed && normalizedLength > 0 && text.length <= 500

  const canReview = draft.status === 'needs_review' && !changed
  const comment = isCommentEvidence(detail.evidence) ? detail.evidence : null

  return (
    <article className="rounded-lg border border-(--ui-stroke-tertiary) bg-(--ui-bg-quinary) p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={statusVariant(draft.status)}>{WORKFLOW_STATUS_LABELS[draft.status]}</Badge>
            <span className="font-mono text-[0.65rem] text-(--ui-text-tertiary)">{draft.id}</span>
          </div>
          <p className="mt-2 text-xs leading-5 text-(--ui-text-secondary)">{detail.lead.rationale}</p>
        </div>
        <span className="text-[0.65rem] text-(--ui-text-tertiary)">意向 {detail.lead.intentScore}/100</span>
      </div>

      <div className="mt-3 grid gap-3 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
        <div className="space-y-3">
          <div>
            <p className="text-[0.65rem] font-medium tracking-wide text-(--ui-text-tertiary)">原始公开评论</p>
            <p className="mt-1 text-xs leading-5 text-(--ui-text-primary)">
              {comment?.text || detail.evidence.text || '该事件没有可展示文本'}
            </p>
            <div className="mt-1 flex flex-wrap gap-2 text-[0.65rem] text-(--ui-text-tertiary)">
              <span>{detail.evidence.authorLabel || '匿名公开用户'}</span>
              {comment && (
                <a
                  className="text-primary hover:underline"
                  href={comment.contentItem.url}
                  rel="noreferrer"
                  target="_blank"
                >
                  查看来源作品
                </a>
              )}
            </div>
          </div>

          <div>
            <p className="text-[0.65rem] font-medium tracking-wide text-(--ui-text-tertiary)">知识依据</p>
            {draft.knowledgeRefs.length > 0 ? (
              <ul className="mt-1 space-y-1">
                {draft.knowledgeRefs.map(reference => (
                  <li
                    className="flex items-center justify-between gap-2 text-xs"
                    key={`${reference.id}:${reference.version}`}
                  >
                    <span className="truncate text-(--ui-text-secondary)">{reference.label}</span>
                    <code className="shrink-0 text-[0.65rem] text-(--ui-text-tertiary)" title={reference.version}>
                      {versionLabel(reference.version)}
                    </code>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-xs text-(--ui-text-tertiary)">没有知识引用，只能使用澄清式回复。</p>
            )}
          </div>

          {draft.policyFindings.length > 0 && (
            <div>
              <p className="text-[0.65rem] font-medium tracking-wide text-amber-600 dark:text-amber-300">策略提醒</p>
              <div className="mt-1 flex flex-wrap gap-1">
                {draft.policyFindings.map(finding => (
                  <Badge key={finding} variant="warn">
                    {finding}
                  </Badge>
                ))}
              </div>
            </div>
          )}
        </div>

        <div>
          <label
            className="text-[0.65rem] font-medium tracking-wide text-(--ui-text-tertiary)"
            htmlFor={`draft-${draft.id}`}
          >
            待审核回复
          </label>
          <Textarea
            aria-label={`回复草稿 ${draft.id}`}
            className="mt-1 min-h-28 resize-y text-xs leading-5"
            disabled={busy || draft.status === 'superseded' || Boolean(actionResult)}
            id={`draft-${draft.id}`}
            maxLength={500}
            onChange={event => setText(event.target.value)}
            value={text}
          />
          <div className="mt-1 flex items-center justify-between gap-2 text-[0.65rem] text-(--ui-text-tertiary)">
            <span>
              {actionResult
                ? '外部动作已绑定此草稿版本，文本已冻结。'
                : changed
                  ? '文本已变化，必须保存为新版本后重新审核。'
                  : `SHA-256 ${draft.textSha256.slice(0, 12)}`}
            </span>
            <span>{text.length}/500</span>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            {changed && (
              <Button disabled={!canRevise || busy} onClick={() => void onRevise(draft.id, text)} size="sm">
                保存为新版本
              </Button>
            )}
            {draft.status === 'needs_review' && (
              <>
                <Button disabled={!canReview || busy} onClick={() => void onApprove(draft.id)} size="sm">
                  批准文案
                </Button>
                <Button
                  disabled={!canReview || busy}
                  onClick={() => void onReject(draft.id)}
                  size="sm"
                  variant="secondary"
                >
                  拒绝文案
                </Button>
              </>
            )}
            <span className="text-[0.65rem] leading-4 text-(--ui-text-tertiary)">内容审核不授予外部发送权限。</span>
          </div>
        </div>
      </div>

      {(draft.status === 'approved' || actionResult) && (
        <ExternalActionPanel
          actionResult={actionResult}
          busy={busyAction}
          draft={draft}
          onExecute={onExecuteAction}
          onPrepare={onPrepareAction}
          onRequestApproval={onRequestActionApproval}
          onVerify={onVerifyAction}
          operatorBrowserReady={operatorBrowserReady}
        />
      )}
    </article>
  )
}

export function ReplyReview({
  actions,
  busyActionKey,
  busyDraftId,
  className,
  leads,
  loading,
  operatorBrowserReady,
  onApprove,
  onExecuteAction,
  onPrepareAction,
  onReject,
  onRequestActionApproval,
  onRevise,
  onVerifyAction
}: ReplyReviewProps) {
  const queue = leads.flatMap(detail => detail.drafts.map(draft => ({ detail, draft })))
  const actionsByDraft = new Map(actions.map(result => [result.action.draftId, result]))
  const [selectedDraftId, setSelectedDraftId] = useState<string | null>(null)

  const activeDraftId =
    selectedDraftId && queue.some(item => item.draft.id === selectedDraftId)
      ? selectedDraftId
      : queue[0]?.draft.id || null

  const activeItem = useMemo(() => queue.find(item => item.draft.id === activeDraftId) || null, [activeDraftId, queue])

  useEffect(() => {
    if (activeDraftId !== selectedDraftId) {
      setSelectedDraftId(activeDraftId)
    }
  }, [activeDraftId, selectedDraftId])

  return (
    <section
      className={cn(
        'overflow-hidden rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)',
        className
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
            <Codicon className="text-(--ui-text-tertiary)" name="comment-draft" />
            回复审核队列
          </h2>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">先审核内容。外部动作审批和实际发送属于后续独立步骤。</p>
        </div>
        <span className="text-xs text-(--ui-text-tertiary)">{queue.length} 条</span>
      </div>

      {loading && queue.length === 0 ? (
        <div className="grid gap-2 p-4">
          <Skeleton className="h-32 w-full" />
          <Skeleton className="h-32 w-full" />
        </div>
      ) : queue.length === 0 ? (
        <div className="grid min-h-44 place-items-center px-4 py-8 text-center">
          <div>
            <p className="text-sm text-(--ui-text-secondary)">没有待审核回复</p>
            <p className="mt-1 text-xs leading-5 text-(--ui-text-tertiary)">
              让 Agent 根据已选知识库生成草稿后，会在这里显示。
            </p>
          </div>
        </div>
      ) : activeItem ? (
        <div className="grid min-h-0 lg:grid-cols-[17rem_minmax(0,1fr)]">
          <aside
            aria-label="回复审核队列"
            className="max-h-[calc(100vh-15rem)] overflow-y-auto border-b border-(--ui-stroke-tertiary) lg:border-r lg:border-b-0"
          >
            <div className="divide-y divide-(--ui-stroke-tertiary)">
              {queue.map(({ detail, draft }) => {
                const active = draft.id === activeDraftId
                const action = actionsByDraft.get(draft.id)?.action

                const evidenceText = isCommentEvidence(detail.evidence)
                  ? detail.evidence.text
                  : detail.evidence.text || ''

                return (
                  <button
                    aria-current={active ? 'true' : undefined}
                    className={cn(
                      'w-full px-3 py-3 text-left transition-colors hover:bg-(--ui-control-hover-background)',
                      active && 'bg-(--ui-control-active-background)'
                    )}
                    key={draft.id}
                    onClick={() => setSelectedDraftId(draft.id)}
                    type="button"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <Badge variant={statusVariant(draft.status)}>{WORKFLOW_STATUS_LABELS[draft.status]}</Badge>
                      <span className="text-[0.65rem] text-(--ui-text-tertiary)">{detail.lead.intentScore}/100</span>
                    </div>
                    <p className="mt-2 line-clamp-2 text-xs leading-5 text-(--ui-text-secondary)">
                      {evidenceText || '无公开评论文本'}
                    </p>
                    {action ? (
                      <p className="mt-1 text-[0.65rem] text-(--ui-text-tertiary)">
                        外部动作：{WORKFLOW_STATUS_LABELS[action.status]}
                      </p>
                    ) : null}
                  </button>
                )
              })}
            </div>
          </aside>
          <div className="max-h-[calc(100vh-15rem)] overflow-y-auto p-3">
            <DraftCard
              actionResult={actionsByDraft.get(activeItem.draft.id)}
              busy={busyDraftId === activeItem.draft.id}
              busyAction={
                busyActionKey === activeItem.draft.id ||
                busyActionKey === actionsByDraft.get(activeItem.draft.id)?.action.actionId
              }
              detail={activeItem.detail}
              draft={activeItem.draft}
              onApprove={onApprove}
              onExecuteAction={onExecuteAction}
              onPrepareAction={onPrepareAction}
              onReject={onReject}
              onRequestActionApproval={onRequestActionApproval}
              onRevise={onRevise}
              onVerifyAction={onVerifyAction}
              operatorBrowserReady={operatorBrowserReady}
            />
          </div>
        </div>
      ) : null}
    </section>
  )
}

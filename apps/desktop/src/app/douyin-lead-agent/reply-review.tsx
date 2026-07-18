import type { CommentEvidence, LeadDetail, ReplyActionStatus, ReplyDraft, ReplyDraftStatus } from '@hermes/shared'
import { useState } from 'react'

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
  busyDraftId: null | string
  className?: string
  leads: LeadDetail[]
  loading: boolean
  onApprove: (draftId: string) => Promise<void> | void
  onReject: (draftId: string) => Promise<void> | void
  onRevise: (draftId: string, text: string) => Promise<void> | void
}

function isCommentEvidence(evidence: LeadDetail['evidence']): evidence is CommentEvidence {
  return 'contentItem' in evidence
}

function statusVariant(status: ReplyDraftStatus): 'default' | 'destructive' | 'muted' | 'warn' {
  if (status === 'approved') return 'default'
  if (status === 'rejected') return 'destructive'
  if (status === 'needs_review') return 'warn'
  return 'muted'
}

function versionLabel(version: string): string {
  const value = version.startsWith('sha256:') ? version.slice(7) : version

  return value.length > 12 ? value.slice(0, 12) : value
}

function DraftCard({
  busy,
  detail,
  draft,
  onApprove,
  onReject,
  onRevise
}: {
  busy: boolean
  detail: LeadDetail
  draft: ReplyDraft
  onApprove: ReplyReviewProps['onApprove']
  onReject: ReplyReviewProps['onReject']
  onRevise: ReplyReviewProps['onRevise']
}) {
  const [text, setText] = useState(draft.text)
  const changed = text !== draft.text
  const normalizedLength = text.trim().length
  const canRevise = draft.status !== 'superseded' && changed && normalizedLength > 0 && text.length <= 500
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
            disabled={busy || draft.status === 'superseded'}
            id={`draft-${draft.id}`}
            maxLength={500}
            onChange={event => setText(event.target.value)}
            value={text}
          />
          <div className="mt-1 flex items-center justify-between gap-2 text-[0.65rem] text-(--ui-text-tertiary)">
            <span>
              {changed ? '文本已变化，必须保存为新版本后重新审核。' : `SHA-256 ${draft.textSha256.slice(0, 12)}`}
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
    </article>
  )
}

export function ReplyReview({
  busyDraftId,
  className,
  leads,
  loading,
  onApprove,
  onReject,
  onRevise
}: ReplyReviewProps) {
  const queue = leads.flatMap(detail => detail.drafts.map(draft => ({ detail, draft })))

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
      ) : (
        <div className="grid gap-3 p-3">
          {queue.map(({ detail, draft }) => (
            <DraftCard
              busy={busyDraftId === draft.id}
              detail={detail}
              draft={draft}
              key={draft.id}
              onApprove={onApprove}
              onReject={onReject}
              onRevise={onRevise}
            />
          ))}
        </div>
      )}
    </section>
  )
}

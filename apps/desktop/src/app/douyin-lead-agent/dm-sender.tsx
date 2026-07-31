import type { DirectMessageAction, DirectMessageAutomationPolicy, LiveLead } from '@hermes/shared'
import { useEffect, useMemo, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

export type DmTarget = LiveLead

interface DmSenderProps {
  automationPolicy: DirectMessageAutomationPolicy | null
  className?: string
  onConfirm: (target: LiveLead, message: string) => Promise<void>
  onResume: (action: DirectMessageAction) => Promise<void>
  target: LiveLead | null
}

function latestDraft(target: LiveLead | null) {
  return target?.drafts.find(draft => !['rejected', 'superseded'].includes(draft.status)) ?? null
}

function latestAction(target: LiveLead | null) {
  return target?.directMessageActions[0] ?? null
}

function statusLabel(action: DirectMessageAction): string {
  const labels = {
    approved: '已批准，待 Agent 执行',
    blocked: '已阻止',
    dispatched: '已越过发送边界，等待核验',
    pending_approval: '等待本页确认',
    target_verified: '目标已核对，等待发送许可',
    unknown: '发送结果不确定，只能回读核验',
    verification_failed: '发送未验证，只能回读核验',
    verified: '已发送并验证'
  } as const

  return labels[action.status]
}

export function DmSender({ automationPolicy, className, onConfirm, onResume, target }: DmSenderProps) {
  const draft = useMemo(() => latestDraft(target), [target])
  const action = useMemo(() => latestAction(target), [target])
  const [message, setMessage] = useState('')
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setMessage(draft?.text ?? '')
    setError(null)
    setConfirmOpen(false)
  }, [draft?.id, draft?.text, target?.id])

  const resume = async () => {
    if (!action) {
      return
    }

    setBusy(true)
    setError(null)

    try {
      await onResume(action)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Agent 任务未能启动。')
    } finally {
      setBusy(false)
    }
  }

  if (!target) {
    return (
      <section className={cn('rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)', className)}>
        <div className="grid min-h-48 place-items-center px-4 py-8 text-center">
          <div>
            <Codicon className="mx-auto text-(--ui-text-tertiary)" name="mail" />
            <p className="mt-2 text-sm text-(--ui-text-secondary)">未选择审核目标</p>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">从左侧选择一个已验证公开抖音号的高价值用户。</p>
          </div>
        </div>
      </section>
    )
  }

  const lookup = target.lookup
  const canConfirm = lookup?.status === 'verified' && Boolean(message.trim()) && !action
  const readOnlyResume = action && ['dispatched', 'unknown', 'verification_failed'].includes(action.status)
  const canResume = action && ['approved', 'dispatched', 'unknown', 'verification_failed'].includes(action.status)

  return (
    <section className={cn('rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)', className)}>
      <div className="border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
            <Codicon className="text-(--ui-text-tertiary)" name="mail" />
            私信审核与执行
          </h2>
          {automationPolicy && (
            <Badge variant={automationPolicy.eligibleForAutomatic ? 'warn' : 'muted'}>
              {automationPolicy.mode === 'automatic'
                ? `自动额度 ${automationPolicy.remainingDailyCap}/${automationPolicy.dailyCap}`
                : `人工验证 ${automationPolicy.verifiedManualSends}/${automationPolicy.minimumVerifiedManualSends}`}
            </Badge>
          )}
        </div>
        <p className="mt-1 text-xs text-(--ui-text-tertiary)">
          {automationPolicy?.mode === 'automatic'
            ? '自动任务已由规则、主页和可见抖音号绑定；本页仍可处理人工复核。'
            : '人工模式下，每一条私信都必须在本页明确确认一次。'}
        </p>
      </div>

      <div className="p-4">
        <div className="mb-4 rounded-lg border border-(--ui-stroke-tertiary) bg-(--ui-bg-quinary) p-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-xs font-medium text-(--ui-text-primary)">
                {target.authorLabel || target.authorId || '未知用户'}
              </p>
              <p className="mt-1 text-[0.68rem] text-(--ui-text-tertiary)">抖音号：{lookup?.douyinId || '未验证'}</p>
            </div>
            <Badge variant={lookup?.status === 'verified' ? 'default' : 'warn'}>
              {lookup?.status === 'verified' ? '公开 ID 已验证' : '等待 ID 核对'}
            </Badge>
          </div>
          <p className="mt-2 line-clamp-2 text-xs text-(--ui-text-secondary)">{target.text}</p>
          <p className="mt-1 text-[0.65rem] text-(--ui-text-tertiary)">
            {target.messageRule.name} · v{target.messageRule.version}
          </p>
        </div>

        {draft ? (
          <div className="grid gap-3">
            <div className="flex items-center justify-between">
              <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="dm-message">
                最终私信内容
              </label>
              <Badge variant="muted">草稿 {draft.status}</Badge>
            </div>
            <Textarea
              className="min-h-24"
              disabled={Boolean(action)}
              id="dm-message"
              onChange={event => setMessage(event.target.value)}
              value={message}
            />
            {action ? (
              <Alert variant={action.status === 'verified' ? 'default' : 'warning'}>
                <Codicon name={action.status === 'verified' ? 'check' : 'info'} />
                <AlertTitle>{statusLabel(action)}</AlertTitle>
                <AlertDescription>
                  {action.status === 'verified'
                    ? '真实会话已回读到与批准哈希一致的消息。'
                    : readOnlyResume
                      ? '此动作已越过外部写入边界，后续只能核验，不能重新发送。'
                      : '审批记录已持久化；打开 Agent 失败不会丢失该状态。'}
                </AlertDescription>
              </Alert>
            ) : null}
            <div className="flex flex-wrap items-center gap-2">
              {canConfirm && (
                <Button onClick={() => setConfirmOpen(true)} size="sm">
                  <Codicon name="check" />
                  确认并启动单次发送
                </Button>
              )}
              {canResume && (
                <Button disabled={busy} onClick={() => void resume()} size="sm" variant="secondary">
                  <Codicon name={busy ? 'loading' : readOnlyResume ? 'eye' : 'play'} spinning={busy} />
                  {readOnlyResume ? '启动只读核验' : '恢复 Agent 执行'}
                </Button>
              )}
              <span className="text-[0.65rem] text-(--ui-text-tertiary)">
                批准先落库，再启动 Agent；Agent 只接收 action_id。
              </span>
            </div>
          </div>
        ) : (
          <Alert variant="warning">
            <Codicon name="info" />
            <AlertTitle>等待自动生成话术</AlertTitle>
            <AlertDescription>ID 验证成功后，系统会按命中的规则版本生成可编辑草稿。</AlertDescription>
          </Alert>
        )}

        {error && (
          <Alert className="mt-3" variant="destructive">
            <Codicon name="error" />
            <AlertTitle>操作未完成</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
      </div>

      <ConfirmDialog
        busyLabel="正在保存批准…"
        confirmLabel="确认批准并启动"
        description={
          <div className="grid gap-2 text-left">
            <p>
              目标：{target.authorLabel || target.authorId || '未知用户'}（{lookup?.douyinId}）
            </p>
            <p>来源评论：{target.text}</p>
            <p>
              规则：{target.messageRule.name} v{target.messageRule.version}
            </p>
            <p className="whitespace-pre-wrap rounded bg-(--ui-bg-quinary) p-2">{message.trim()}</p>
            <p>确认后该动作只允许领取一次发送许可；结果不确定时不会重发。</p>
          </div>
        }
        doneLabel="已批准"
        onClose={() => setConfirmOpen(false)}
        onConfirm={() => onConfirm(target, message.trim())}
        open={confirmOpen}
        title="确认发送这条私信？"
      />
    </section>
  )
}

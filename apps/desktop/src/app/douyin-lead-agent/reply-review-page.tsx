import type { DouyinLeadClient, ReplyActionResult } from '@hermes/shared'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Codicon } from '@/components/ui/codicon'
import { cn } from '@/lib/utils'

import { douyinLeadErrorState } from './client'
import { ReplyReview } from './reply-review'

export type ReplyReviewClient = Pick<
  DouyinLeadClient,
  | 'approveDraft'
  | 'executeReplyAction'
  | 'getHealth'
  | 'getLead'
  | 'getReplyAction'
  | 'listLeads'
  | 'listReplyActions'
  | 'prepareReplyAction'
  | 'rejectDraft'
  | 'requestReplyApproval'
  | 'reviseDraft'
  | 'verifyReplyAction'
>

// Public research comments cannot be proven to belong to the operator's own account.
// Keep external reply actions disabled until an account-bound comment source exists.
const SELF_ACCOUNT_COMMENT_HANDOFF_ENABLED = false

export function ReplyReviewPage({ className, client }: { className?: string; client: ReplyReviewClient }) {
  const queryClient = useQueryClient()
  const [busyDraftId, setBusyDraftId] = useState<string | null>(null)
  const [busyActionKey, setBusyActionKey] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const leadsQuery = useQuery({
    enabled: SELF_ACCOUNT_COMMENT_HANDOFF_ENABLED,
    queryFn: async () => {
      const page = await client.listLeads({ limit: 100 })

      return Promise.all(page.items.map(lead => client.getLead(lead.id)))
    },
    queryKey: ['douyin-lead', 'reply-review', 'leads']
  })

  const actionsQuery = useQuery({
    enabled: SELF_ACCOUNT_COMMENT_HANDOFF_ENABLED,
    queryFn: async () => {
      const page = await client.listReplyActions({ limit: 100 })

      return Promise.all(page.items.map(action => client.getReplyAction(action.actionId)))
    },
    queryKey: ['douyin-lead', 'reply-review', 'actions']
  })

  const healthQuery = useQuery({
    enabled: SELF_ACCOUNT_COMMENT_HANDOFF_ENABLED,
    queryFn: () => client.getHealth(),
    queryKey: ['douyin-lead', 'reply-review', 'health'],
    refetchInterval: 10_000
  })

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'reply-review'] }),
      queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'leads'] })
    ])
  }

  const draftMutation = useMutation({
    mutationFn: async (input: { draftId: string; kind: 'approve' | 'reject' | 'revise'; text?: string }) => {
      setBusyDraftId(input.draftId)

      if (input.kind === 'approve') {return client.approveDraft(input.draftId)}

      if (input.kind === 'reject') {return client.rejectDraft(input.draftId)}

      return client.reviseDraft(input.draftId, { text: input.text || '' })
    },
    onError: error => setActionError(douyinLeadErrorState(error, '回复草稿操作失败。').message),
    onMutate: () => setActionError(null),
    onSettled: () => setBusyDraftId(null),
    onSuccess: refresh
  })

  const actionMutation = useMutation({
    mutationFn: async (input: { id: string; kind: 'prepare' | 'approve' | 'execute' | 'verify' }) => {
      setBusyActionKey(input.id)

      if (input.kind === 'prepare') {return client.prepareReplyAction(input.id)}

      if (input.kind === 'approve') {return client.requestReplyApproval(input.id, { expiresInSeconds: 300 })}

      if (input.kind === 'execute') {return client.executeReplyAction(input.id)}

      return client.verifyReplyAction(input.id)
    },
    onError: error => setActionError(douyinLeadErrorState(error, '外部回复动作未完成。').message),
    onMutate: () => setActionError(null),
    onSettled: () => setBusyActionKey(null),
    onSuccess: refresh
  })

  const operatorBrowserReady = healthQuery.data?.checks.operatorBrowser.state === 'ready'
  const queryError = leadsQuery.error || actionsQuery.error

  const visibleError =
    actionError || (queryError ? douyinLeadErrorState(queryError, '回复审核队列加载失败。').message : null)

  return (
    <main className={cn('min-h-0 flex-1 overflow-y-auto', className)}>
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-4 py-5 sm:px-6 sm:py-6">
        <div>
          <h2 className="text-lg font-semibold">评论线索承接</h2>
          <p className="mt-1 text-sm text-(--ui-text-secondary)">
            对自有账号下的已核验评论进行人工承接；不用于对标账号或关键词研究样本。
          </p>
        </div>

        {!SELF_ACCOUNT_COMMENT_HANDOFF_ENABLED ? (
          <Alert>
            <Codicon name="info" />
            <AlertTitle>尚未启用评论线索承接</AlertTitle>
            <AlertDescription>
              当前仅接入公开研究数据，无法确认评论是否属于你的自有账号，因此不会加载队列、生成发送动作或执行回复。启用前需要接入自有账号作品归属、可引用知识库和人工发送流程。
            </AlertDescription>
          </Alert>
        ) : null}

        {visibleError ? (
          <Alert variant="destructive">
            <Codicon name="error" />
            <AlertTitle>回复审核未完成</AlertTitle>
            <AlertDescription>{visibleError}</AlertDescription>
          </Alert>
        ) : null}

        {SELF_ACCOUNT_COMMENT_HANDOFF_ENABLED ? <ReplyReview
          actions={(actionsQuery.data || []) as ReplyActionResult[]}
          busyActionKey={busyActionKey}
          busyDraftId={busyDraftId}
          leads={leadsQuery.data || []}
          loading={leadsQuery.isPending || actionsQuery.isPending}
          onApprove={draftId => draftMutation.mutate({ draftId, kind: 'approve' })}
          onExecuteAction={actionId => actionMutation.mutate({ id: actionId, kind: 'execute' })}
          onPrepareAction={draftId => actionMutation.mutate({ id: draftId, kind: 'prepare' })}
          onReject={draftId => draftMutation.mutate({ draftId, kind: 'reject' })}
          onRequestActionApproval={actionId => actionMutation.mutate({ id: actionId, kind: 'approve' })}
          onRevise={(draftId, text) => draftMutation.mutate({ draftId, kind: 'revise', text })}
          onVerifyAction={actionId => actionMutation.mutate({ id: actionId, kind: 'verify' })}
          operatorBrowserReady={operatorBrowserReady}
        /> : null}
      </div>
    </main>
  )
}

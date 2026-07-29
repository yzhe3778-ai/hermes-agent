import type { LiveLead } from '@hermes/shared'
import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { cn } from '@/lib/utils'

export type LeadIdEntry = LiveLead

interface LeadIdListProps {
  className?: string
  entries: LiveLead[]
  onLaunchLookup: (entry: LiveLead) => Promise<void>
  onRetryLookup: (entry: LiveLead) => Promise<void>
  onSelectDm: (entry: LiveLead) => void
}

function actionLabel(entry: LiveLead): string | null {
  const action = entry.directMessageActions[0]

  if (!action) {
    return null
  }

  const labels = {
    approved: '已批准，待执行',
    blocked: '已阻止',
    dispatched: '已发送，待核验',
    pending_approval: '待确认',
    target_verified: '目标已核对',
    unknown: '发送结果不确定',
    verification_failed: '发送未验证',
    verified: '已发送并验证'
  } as const

  return labels[action.status]
}

export function LeadIdList({ className, entries, onLaunchLookup, onRetryLookup, onSelectDm }: LeadIdListProps) {
  const [busyId, setBusyId] = useState<string | null>(null)

  const run = async (entry: LiveLead, action: (entry: LiveLead) => Promise<void>) => {
    setBusyId(entry.id)

    try {
      await action(entry)
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section className={cn('rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)', className)}>
      <div className="flex items-center justify-between border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
            <Codicon className="text-(--ui-text-tertiary)" name="person" />
            自动识别的高价值用户
          </h2>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">
            规则命中后自动建档；已采集公开主页链接的用户会优先直达核对，其他用户再按昵称核对。
          </p>
        </div>
        <span className="text-xs text-(--ui-text-tertiary)">{entries.length} 人</span>
      </div>

      {entries.length === 0 ? (
        <div className="grid min-h-32 place-items-center px-4 py-8 text-center">
          <div>
            <p className="text-sm text-(--ui-text-secondary)">暂无命中用户</p>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">启用消息规则并开始直播监控后，命中评论会自动出现。</p>
          </div>
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[52rem] table-fixed text-left text-xs">
            <thead className="border-b border-(--ui-stroke-tertiary) bg-(--ui-bg-quinary) text-[0.65rem] text-(--ui-text-tertiary)">
              <tr>
                <th className="w-[17%] px-3 py-2 font-medium">昵称</th>
                <th className="w-[19%] px-3 py-2 font-medium">抖音号</th>
                <th className="w-[24%] px-3 py-2 font-medium">命中评论</th>
                <th className="w-[16%] px-3 py-2 font-medium">状态</th>
                <th className="w-[24%] px-3 py-2 font-medium">操作</th>
              </tr>
            </thead>
            <tbody>
              {entries.map(entry => {
                const lookup = entry.lookup
                const dmStatus = actionLabel(entry)

                const hasTerminalDm = entry.directMessageActions.some(action =>
                  ['dispatched', 'unknown', 'verification_failed', 'verified', 'blocked'].includes(action.status)
                )

                return (
                  <tr className="border-b border-(--ui-stroke-tertiary) last:border-b-0" key={entry.id}>
                    <td className="px-3 py-3 align-top">
                      <p className="font-medium text-(--ui-text-primary)">
                        {entry.authorLabel || entry.authorId || '未知用户'}
                      </p>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {entry.matchedKeywords.map(keyword => (
                          <Badge key={keyword} variant="muted">
                            {keyword}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-3 py-3 align-top">
                      {lookup?.douyinId ? (
                        <code className="rounded bg-(--ui-bg-quinary) px-1.5 py-0.5 text-(--ui-text-primary)">
                          {lookup.douyinId}
                        </code>
                      ) : (
                        <span className="text-(--ui-text-tertiary)">未验证</span>
                      )}
                    </td>
                    <td className="px-3 py-3 align-top">
                      <p className="line-clamp-2 leading-5 text-(--ui-text-secondary)">{entry.text}</p>
                      <p className="mt-1 text-[0.65rem] text-(--ui-text-tertiary)">
                        {entry.messageRule.name} · v{entry.messageRule.version}
                      </p>
                    </td>
                    <td className="px-3 py-3 align-top">
                      <div className="flex flex-col items-start gap-1">
                        <Badge
                          variant={
                            lookup?.status === 'verified'
                              ? 'default'
                              : ['failed', 'not_found', 'blocked'].includes(lookup?.status ?? '')
                                ? 'destructive'
                                : 'muted'
                          }
                        >
                          {lookup?.status === 'verified'
                            ? 'ID 已验证'
                            : lookup?.status === 'resolving'
                              ? '正在核对 ID'
                              : lookup?.status === 'queued'
                                ? lookup.profileUrl
                                  ? '主页已获取，待核对'
                                  : '等待核对 ID'
                                : lookup?.status === 'ambiguous'
                                  ? '身份需人工核对'
                                  : lookup
                                    ? 'ID 核对失败'
                                    : '缺少公开昵称'}
                        </Badge>
                        {dmStatus && (
                          <Badge variant={dmStatus === '已发送并验证' ? 'default' : 'warn'}>{dmStatus}</Badge>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-3 align-top">
                      <div className="flex flex-wrap gap-1.5">
                        {lookup?.status === 'queued' && (
                          <Button
                            disabled={busyId === entry.id}
                            onClick={() => void run(entry, onLaunchLookup)}
                            size="sm"
                            variant="secondary"
                          >
                            <Codicon name={busyId === entry.id ? 'loading' : 'search'} spinning={busyId === entry.id} />
                            {lookup.profileUrl ? '打开主页核对' : '核对 ID'}
                          </Button>
                        )}
                        {lookup && ['ambiguous', 'blocked', 'failed', 'not_found'].includes(lookup.status) && (
                          <Button
                            disabled={busyId === entry.id}
                            onClick={() => void run(entry, onRetryLookup)}
                            size="sm"
                            variant="secondary"
                          >
                            <Codicon
                              name={busyId === entry.id ? 'loading' : 'refresh'}
                              spinning={busyId === entry.id}
                            />
                            明确重试
                          </Button>
                        )}
                        {lookup?.status === 'verified' && !hasTerminalDm && (
                          <Button onClick={() => onSelectDm(entry)} size="sm">
                            <Codicon name="mail" />
                            {entry.directMessageActions[0]?.status === 'approved' ? '恢复执行' : '审核私信'}
                          </Button>
                        )}
                        {hasTerminalDm && (
                          <Button onClick={() => onSelectDm(entry)} size="sm" variant="secondary">
                            <Codicon name="eye" />
                            查看结果
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

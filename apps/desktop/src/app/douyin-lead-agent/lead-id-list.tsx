import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { cn } from '@/lib/utils'

export interface LeadIdEntry {
  id: string
  nickname: string
  douyinId: string | null
  profileUrl: string | null
  sourceRoom: string
  status: 'ambiguous' | 'blocked' | 'failed' | 'not_found' | 'pending' | 'queued' | 'verified'
  comment: string
  addedAt: string
}

interface LeadIdListProps {
  className?: string
  entries: LeadIdEntry[]
  onLookupId?: (entry: LeadIdEntry) => Promise<void>
  onRemoveEntry?: (id: string) => void
  onSendDm?: (entry: LeadIdEntry) => void
}

export function LeadIdList({ className, entries, onLookupId, onRemoveEntry, onSendDm }: LeadIdListProps) {
  const [lookupLoading, setLookupLoading] = useState<string | null>(null)

  const handleLookup = async (entry: LeadIdEntry) => {
    setLookupLoading(entry.id)

    try {
      await onLookupId?.(entry)
    } finally {
      setLookupLoading(null)
    }
  }

  return (
    <section className={cn('rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)', className)}>
      <div className="flex items-center justify-between border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
            <Codicon className="text-(--ui-text-tertiary)" name="person" />
            高意向用户 ID 列表
          </h2>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">
            从直播间筛选的用户，点击"获取 ID"解析抖音号，然后发送私信。
          </p>
        </div>
        <span className="text-xs text-(--ui-text-tertiary)">{entries.length} 人</span>
      </div>

      {entries.length === 0 ? (
        <div className="grid min-h-32 place-items-center px-4 py-8 text-center">
          <div>
            <p className="text-sm text-(--ui-text-secondary)">暂无高意向用户</p>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">
              在直播间监控页面点击评论标记高意向用户
            </p>
          </div>
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[48rem] table-fixed text-left text-xs">
            <thead className="border-b border-(--ui-stroke-tertiary) bg-(--ui-bg-quinary) text-[0.65rem] text-(--ui-text-tertiary)">
              <tr>
                <th className="w-[18%] px-3 py-2 font-medium">昵称</th>
                <th className="w-[22%] px-3 py-2 font-medium">抖音号</th>
                <th className="w-[20%] px-3 py-2 font-medium">来源评论</th>
                <th className="w-[12%] px-3 py-2 font-medium">状态</th>
                <th className="w-[28%] px-3 py-2 font-medium">操作</th>
              </tr>
            </thead>
            <tbody>
              {entries.map(entry => (
                <tr className="border-b border-(--ui-stroke-tertiary) last:border-b-0" key={entry.id}>
                  <td className="px-3 py-3 align-top">
                    <p className="font-medium text-(--ui-text-primary)">{entry.nickname}</p>
                    <p className="mt-1 text-[0.68rem] text-(--ui-text-tertiary)">{entry.sourceRoom}</p>
                  </td>
                  <td className="px-3 py-3 align-top">
                    {entry.douyinId ? (
                      <code className="rounded bg-(--ui-bg-quinary) px-1.5 py-0.5 text-(--ui-text-primary)">
                        {entry.douyinId}
                      </code>
                    ) : (
                      <span className="text-(--ui-text-tertiary)">未获取</span>
                    )}
                  </td>
                  <td className="px-3 py-3 align-top">
                    <p className="line-clamp-2 leading-5 text-(--ui-text-secondary)">{entry.comment}</p>
                  </td>
                  <td className="px-3 py-3 align-top">
                    <Badge
                      variant={entry.status === 'verified' ? 'default' : ['failed', 'not_found', 'blocked'].includes(entry.status) ? 'destructive' : 'muted'}
                    >
                      {entry.status === 'verified'
                        ? '已验证'
                        : entry.status === 'queued'
                          ? '等待核对'
                          : entry.status === 'ambiguous'
                            ? '需要人工核对'
                            : ['failed', 'not_found', 'blocked'].includes(entry.status)
                              ? '获取失败'
                              : '待获取'}
                    </Badge>
                  </td>
                  <td className="px-3 py-3 align-top">
                    <div className="flex flex-wrap gap-1.5">
                      {entry.status !== 'verified' && (
                        <Button
                          disabled={lookupLoading === entry.id}
                          onClick={() => void handleLookup(entry)}
                          size="sm"
                          variant="secondary"
                        >
                          <Codicon
                            name={lookupLoading === entry.id ? 'loading' : 'search'}
                            spinning={lookupLoading === entry.id}
                          />
                          获取 ID
                        </Button>
                      )}
                      {entry.status === 'verified' && (
                        <Button onClick={() => onSendDm?.(entry)} size="sm" variant="default">
                          <Codicon name="mail" />
                          发私信
                        </Button>
                      )}
                      <Button onClick={() => onRemoveEntry?.(entry.id)} size="sm" variant="text">
                        <Codicon name="trash" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

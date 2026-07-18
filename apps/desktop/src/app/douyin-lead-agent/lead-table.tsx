import type { CommentEvidence, LeadDetail } from '@hermes/shared'

import { Badge } from '@/components/ui/badge'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'

interface LeadTableProps {
  leads: LeadDetail[]
  loading: boolean
}

function isCommentEvidence(evidence: LeadDetail['evidence']): evidence is CommentEvidence {
  return 'contentItem' in evidence
}

function compactTimestamp(value: string): string {
  return value.replace('T', ' ').slice(0, 16)
}

function scoreTone(score: number): string {
  if (score >= 80) {
    return 'text-emerald-600 dark:text-emerald-300'
  }

  if (score >= 60) {
    return 'text-amber-600 dark:text-amber-300'
  }

  return 'text-(--ui-text-secondary)'
}

export function LeadTable({ leads, loading }: LeadTableProps) {
  return (
    <section className="overflow-hidden rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
            <Codicon className="text-(--ui-text-tertiary)" name="filter-filled" />
            需求线索
          </h2>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">评分只用于排序，证据和理由始终一起展示。</p>
        </div>
        <span className="text-xs text-(--ui-text-tertiary)">{leads.length} 条</span>
      </div>

      {loading && leads.length === 0 ? (
        <div className="grid gap-2 p-4">
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-12 w-full" />
        </div>
      ) : leads.length === 0 ? (
        <div className="grid min-h-44 place-items-center px-4 py-8 text-center">
          <div>
            <p className="text-sm text-(--ui-text-secondary)">还没有候选线索</p>
            <p className="mt-1 text-xs leading-5 text-(--ui-text-tertiary)">采集完成不代表线索评分已经完成。</p>
          </div>
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[64rem] table-fixed text-left text-xs">
            <thead className="border-b border-(--ui-stroke-tertiary) bg-(--ui-bg-quinary) text-[0.65rem] text-(--ui-text-tertiary)">
              <tr>
                <th className="w-[30%] px-3 py-2 font-medium">公开评论证据</th>
                <th className="w-[9%] px-3 py-2 font-medium">意向分</th>
                <th className="w-[25%] px-3 py-2 font-medium">评分理由</th>
                <th className="w-[19%] px-3 py-2 font-medium">标签与风险</th>
                <th className="w-[17%] px-3 py-2 font-medium">采集时间</th>
              </tr>
            </thead>
            <tbody>
              {leads.map(({ evidence, lead }) => {
                const comment = isCommentEvidence(evidence) ? evidence : null

                return (
                  <tr className="border-b border-(--ui-stroke-tertiary) last:border-b-0" key={lead.id}>
                    <td className="px-3 py-3 align-top">
                      <p className="line-clamp-3 leading-5 text-(--ui-text-primary)">
                        {comment?.text || evidence.text || '该事件没有可展示文本'}
                      </p>
                      <div className="mt-2 flex min-w-0 items-center gap-2 text-[0.68rem] text-(--ui-text-tertiary)">
                        <span className="truncate">{evidence.authorLabel || '匿名公开用户'}</span>
                        {comment && (
                          <a
                            className="shrink-0 text-primary underline-offset-2 hover:underline"
                            href={comment.contentItem.url}
                            rel="noreferrer"
                            target="_blank"
                          >
                            查看来源作品
                          </a>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-3 align-top">
                      <span className={`text-lg font-semibold tabular-nums ${scoreTone(lead.intentScore)}`}>
                        {lead.intentScore}
                      </span>
                      <span className="ml-0.5 text-[0.65rem] text-(--ui-text-tertiary)">/100</span>
                    </td>
                    <td className="px-3 py-3 align-top leading-5 text-(--ui-text-secondary)">{lead.rationale}</td>
                    <td className="px-3 py-3 align-top">
                      <div className="flex flex-wrap gap-1">
                        {lead.intentLabels.map(label => (
                          <Badge key={label}>{label}</Badge>
                        ))}
                        {lead.riskLabels.map(label => (
                          <Badge key={label} variant="warn">
                            {label}
                          </Badge>
                        ))}
                        {lead.intentLabels.length === 0 && lead.riskLabels.length === 0 && (
                          <span className="text-(--ui-text-tertiary)">无标签</span>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-3 align-top font-mono text-[0.68rem] text-(--ui-text-tertiary)">
                      {compactTimestamp(lead.createdAt)}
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

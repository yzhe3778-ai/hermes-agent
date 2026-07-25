import { useState } from 'react'

import { Codicon } from '@/components/ui/codicon'
import { cn } from '@/lib/utils'

import { DmSender, type DmTarget } from './dm-sender'
import { KnowledgeBase, type KnowledgeRule } from './knowledge-base'
import { LeadIdList } from './lead-id-list'
import { LiveRoomMonitor } from './live-room-monitor'

interface LeadIdEntry {
  id: string
  nickname: string
  douyinId: string | null
  profileUrl: string | null
  sourceRoom: string
  status: 'pending' | 'verified' | 'failed'
  comment: string
  addedAt: string
}

interface LeadGenFlowProps {
  className?: string
  onLookupId?: (entry: LeadIdEntry) => Promise<void>
  onOpenOperatorBrowser?: () => void
  onSendDm?: (target: DmTarget, message: string) => Promise<{ success: boolean; error?: string }>
}

export function LeadGenFlow({ className, onLookupId, onOpenOperatorBrowser, onSendDm }: LeadGenFlowProps) {
  const [leadEntries, setLeadEntries] = useState<LeadIdEntry[]>([])
  const [knowledgeRules, setKnowledgeRules] = useState<KnowledgeRule[]>([])
  const [dmTarget, setDmTarget] = useState<DmTarget | null>(null)

  const handleSelectHighIntentLead = (lead: { nickname: string; comment: string; roomUrl: string }) => {
    const entry: LeadIdEntry = {
      addedAt: new Date().toISOString(),
      comment: lead.comment,
      douyinId: null,
      id: `lead_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      nickname: lead.nickname,
      profileUrl: null,
      sourceRoom: lead.roomUrl,
      status: 'pending'
    }

    setLeadEntries(prev => {
      // 避免重复添加同一用户
      if (prev.some(e => e.nickname === entry.nickname && e.comment === entry.comment)) {
        return prev
      }
      return [...prev, entry]
    })
  }

  const handleLookupId = async (entry: LeadIdEntry) => {
    if (!onLookupId) return

    try {
      await onLookupId(entry)
      // 更新状态为已验证（实际应由后端返回）
      setLeadEntries(prev =>
        prev.map(e =>
          e.id === entry.id
            ? { ...e, douyinId: '待后端返回', profileUrl: '待后端返回', status: 'verified' as const }
            : e
        )
      )
    } catch {
      setLeadEntries(prev => prev.map(e => (e.id === entry.id ? { ...e, status: 'failed' as const } : e)))
    }
  }

  const handleRemoveEntry = (id: string) => {
    setLeadEntries(prev => prev.filter(e => e.id !== id))
    if (dmTarget?.id === id) {
      setDmTarget(null)
    }
  }

  const handleSendDm = (entry: LeadIdEntry) => {
    if (!entry.douyinId || !entry.profileUrl) return

    setDmTarget({
      comment: entry.comment,
      douyinId: entry.douyinId,
      id: entry.id,
      nickname: entry.nickname,
      profileUrl: entry.profileUrl,
      sourceRoom: entry.sourceRoom
    })
  }

  return (
    <div className={cn('grid gap-5 lg:grid-cols-2', className)}>
      <div className="flex flex-col gap-5">
        <LiveRoomMonitor
          client={{} as never}
          onOpenOperatorBrowser={onOpenOperatorBrowser}
          onSelectHighIntentLead={handleSelectHighIntentLead}
        />
        <LeadIdList
          client={{} as never}
          entries={leadEntries}
          onLookupId={handleLookupId}
          onRemoveEntry={handleRemoveEntry}
          onSendDm={handleSendDm}
        />
      </div>

      <div className="flex flex-col gap-5">
        <KnowledgeBase onRulesChange={setKnowledgeRules} rules={knowledgeRules} />
        <DmSender
          knowledgeRules={knowledgeRules}
          onSend={onSendDm}
          target={dmTarget}
        />
      </div>
    </div>
  )
}

import type { DouyinLeadClient, ProfileLookup } from '@hermes/shared'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { cn } from '@/lib/utils'

import { DmSender, type DmTarget } from './dm-sender'
import { KnowledgeBase, type KnowledgeRule } from './knowledge-base'
import { type LeadIdEntry, LeadIdList } from './lead-id-list'
import { LiveRoomMonitor } from './live-room-monitor'

export type LeadGenFlowClient = Pick<
  DouyinLeadClient,
  'createLiveSession' | 'enqueueProfileLookup' | 'listLiveEvents' | 'listProfileLookups' | 'stopLiveSession'
>

const KNOWLEDGE_STORAGE_KEY = 'douyin-lead:knowledge-rules:v1'

interface LeadGenFlowProps {
  className?: string
  client: LeadGenFlowClient
  cwd: string
  onLaunchAgent: (request: {
    cwd: string
    presentation?: 'current' | 'window'
    profileId: string
    prompt: string
  }) => Promise<boolean>
  onOpenOperatorBrowser?: () => void
}

function restoreKnowledgeRules(): KnowledgeRule[] {
  if (typeof localStorage === 'undefined') {return []}

  try {
    const parsed = JSON.parse(localStorage.getItem(KNOWLEDGE_STORAGE_KEY) || '[]')

    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function mergeLookup(entry: LeadIdEntry, lookup: ProfileLookup): LeadIdEntry {
  return {
    ...entry,
    douyinId: lookup.douyinId,
    id: lookup.id,
    nickname: lookup.nickname,
    profileUrl: lookup.profileUrl,
    sourceRoom: lookup.roomUrl,
    status: lookup.status
  }
}

export function LeadGenFlow({ className, client, cwd, onLaunchAgent, onOpenOperatorBrowser }: LeadGenFlowProps) {
  const queryClient = useQueryClient()
  const [leadEntries, setLeadEntries] = useState<LeadIdEntry[]>([])
  const [knowledgeRules, setKnowledgeRules] = useState<KnowledgeRule[]>(restoreKnowledgeRules)
  const [dmTarget, setDmTarget] = useState<DmTarget | null>(null)

  const lookupsQuery = useQuery({
    queryFn: () => client.listProfileLookups({ limit: 100 }),
    queryKey: ['douyin-lead', 'profile-lookups'],
    refetchInterval: query => (query.state.data?.items.some(item => item.status === 'queued') ? 2_000 : 10_000)
  })

  useEffect(() => {
    localStorage.setItem(KNOWLEDGE_STORAGE_KEY, JSON.stringify(knowledgeRules))
  }, [knowledgeRules])

  useEffect(() => {
    if (!lookupsQuery.data) {return}

    const lookups = new Map(lookupsQuery.data.items.map(item => [item.id, item]))
    setLeadEntries(current =>
      current.map(entry => {
        const lookup = lookups.get(entry.id)

        return lookup ? mergeLookup(entry, lookup) : entry
      })
    )
  }, [lookupsQuery.data])

  const handleSelectHighIntentLead = (lead: { nickname: string; comment: string; roomUrl: string }) => {
    const entry: LeadIdEntry = {
      addedAt: new Date().toISOString(),
      comment: lead.comment,
      douyinId: null,
      id: `pending_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      nickname: lead.nickname,
      profileUrl: null,
      sourceRoom: lead.roomUrl,
      status: 'pending'
    }

    setLeadEntries(current =>
      current.some(item => item.nickname === entry.nickname && item.comment === entry.comment)
        ? current
        : [...current, entry]
    )
  }

  const handleLookupId = async (entry: LeadIdEntry) => {
    const lookup = await client.enqueueProfileLookup({ nickname: entry.nickname, roomUrl: entry.sourceRoom })
    setLeadEntries(current => current.map(item => (item.id === entry.id ? mergeLookup(item, lookup) : item)))
    await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'profile-lookups'] })

    const prompt = [
      '请调用 skill_view 加载 douyin-native-profile-id-handoff，并处理唯一指定的公开资料核对任务。',
      `lookup_id: ${lookup.id}`,
      `nickname: ${lookup.nickname}`,
      `room_url: ${lookup.roomUrl}`,
      '使用隔离 Native Chrome / Chrome DevTools MCP 只读核对主页与可见抖音号，将结果写回该 lookup 记录。',
      '遇到重名、登录墙、验证码或风控立即停止并记录 ambiguous/blocked；不要关注、点赞、私信或发送任何内容。'
    ].join('\n')

    const launched = await onLaunchAgent({
      cwd,
      presentation: 'window',
      profileId: 'douyin-lead-agent',
      prompt
    })

    if (!launched) {throw new Error('资料核对任务已入队，但未能打开核对 Agent。')}
  }

  const handleRemoveEntry = (id: string) => {
    setLeadEntries(current => current.filter(entry => entry.id !== id))

    if (dmTarget?.id === id) {setDmTarget(null)}
  }

  const handleSendDm = (entry: LeadIdEntry) => {
    if (!entry.douyinId || !entry.profileUrl) {return}

    setDmTarget({
      comment: entry.comment,
      douyinId: entry.douyinId,
      id: entry.id,
      nickname: entry.nickname,
      profileUrl: entry.profileUrl,
      sourceRoom: entry.sourceRoom
    })
  }

  const handleRequestDmApproval = async (target: DmTarget, message: string) => {
    const prompt = [
      '请调用 skill_view 加载 douyin-dm-lead-recommendation。',
      `lookup_id: ${target.id}`,
      `nickname: ${target.nickname}`,
      `douyin_id: ${target.douyinId}`,
      `profile_url: ${target.profileUrl}`,
      `room_url: ${target.sourceRoom}`,
      `待审核草稿: ${JSON.stringify(message)}`,
      `知识库规则: ${JSON.stringify(knowledgeRules.filter(rule => rule.enabled))}`,
      '先重新读取已验证 lookup，创建独立审批和幂等记录；本次只进入审批，不得发送。等待用户在独立会话明确批准后，才可由独立执行链路发送一次、回读验证并写审计。'
    ].join('\n')

    const launched = await onLaunchAgent({
      cwd,
      presentation: 'window',
      profileId: 'douyin-lead-agent',
      prompt
    })

    return launched ? { success: true } : { success: false, error: '未能打开独立审批会话。' }
  }

  return (
    <div className={cn('grid gap-5 lg:grid-cols-2', className)}>
      <div className="flex flex-col gap-5">
        <LiveRoomMonitor
          client={client}
          onOpenOperatorBrowser={onOpenOperatorBrowser}
          onSelectHighIntentLead={handleSelectHighIntentLead}
        />
        <LeadIdList
          entries={leadEntries}
          onLookupId={handleLookupId}
          onRemoveEntry={handleRemoveEntry}
          onSendDm={handleSendDm}
        />
      </div>

      <div className="flex flex-col gap-5">
        <KnowledgeBase onRulesChange={setKnowledgeRules} rules={knowledgeRules} />
        <DmSender knowledgeRules={knowledgeRules} onSend={handleRequestDmApproval} target={dmTarget} />
      </div>
    </div>
  )
}

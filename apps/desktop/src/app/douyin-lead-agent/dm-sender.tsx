import { useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

import type { KnowledgeRule } from './knowledge-base'

export interface DmTarget {
  id: string
  nickname: string
  douyinId: string
  profileUrl: string
  sourceRoom: string
  comment: string
}

interface DmSenderProps {
  className?: string
  knowledgeRules: KnowledgeRule[]
  onSend?: (target: DmTarget, message: string) => Promise<{ success: boolean; error?: string }>
  target: DmTarget | null
}

function generateMessage(target: DmTarget, rules: KnowledgeRule[]): string {
  const enabledRules = rules.filter(r => r.enabled)
  const comment = target.comment.toLowerCase()

  for (const rule of enabledRules) {
    const matched = rule.triggerKeywords.some(kw => comment.includes(kw.toLowerCase()))

    if (matched) {
      return rule.replyTemplate
    }
  }

  return `你好，看到你在直播间的评论，想跟你详细聊聊～`
}

export function DmSender({ className, knowledgeRules, onSend, target }: DmSenderProps) {
  const [message, setMessage] = useState('')
  const [sending, setSending] = useState(false)
  const [result, setResult] = useState<{ error?: string; success: boolean } | null>(null)

  const handleGenerate = () => {
    if (!target) {return}
    setMessage(generateMessage(target, knowledgeRules))
  }

  const handleSend = async () => {
    if (!target || !message.trim()) {return}

    setSending(true)
    setResult(null)

    try {
      const res = await onSend?.(target, message.trim())
      setResult(res ?? { success: false, error: '发送功能未配置' })
    } catch (error) {
      setResult({ success: false, error: error instanceof Error ? error.message : '发送失败' })
    } finally {
      setSending(false)
    }
  }

  if (!target) {
    return (
      <section className={cn('rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)', className)}>
        <div className="grid min-h-48 place-items-center px-4 py-8 text-center">
          <div>
            <Codicon className="mx-auto text-(--ui-text-tertiary)" name="mail" />
            <p className="mt-2 text-sm text-(--ui-text-secondary)">未选择发送目标</p>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">
              从高意向用户列表中选择一个已验证的用户
            </p>
          </div>
        </div>
      </section>
    )
  }

  return (
    <section className={cn('rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)', className)}>
      <div className="border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
          <Codicon className="text-(--ui-text-tertiary)" name="mail" />
          私信审批
        </h2>
      </div>

      <div className="p-4">
        <div className="mb-4 rounded-lg border border-(--ui-stroke-tertiary) bg-(--ui-bg-quinary) p-3">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-(--ui-text-primary)">{target.nickname}</p>
              <p className="mt-1 text-[0.68rem] text-(--ui-text-tertiary)">抖音号：{target.douyinId}</p>
            </div>
            <Badge variant="default">已验证</Badge>
          </div>
          <p className="mt-2 line-clamp-2 text-xs text-(--ui-text-secondary)">{target.comment}</p>
        </div>

        <div className="grid gap-3">
          <div className="flex items-center justify-between">
            <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="dm-message">
              私信内容
            </label>
            <Button onClick={handleGenerate} size="sm" variant="text">
              <Codicon name="sparkle" />
              根据知识库生成
            </Button>
          </div>

          <Textarea
            className="min-h-24"
            id="dm-message"
            onChange={e => setMessage(e.target.value)}
            placeholder="输入私信内容，或点击上方按钮根据知识库自动生成"
            value={message}
          />

          <div className="flex items-center gap-2">
            <Button
              disabled={sending || !message.trim()}
              onClick={() => void handleSend()}
              size="sm"
            >
              <Codicon name={sending ? 'loading' : 'send'} spinning={sending} />
              {sending ? '正在创建审批…' : '提交审批'}
            </Button>
            <span className="text-[0.65rem] text-(--ui-text-tertiary)">
              提交后不会立即发送；需在独立审批会话明确通过
            </span>
          </div>
        </div>

        {result && (
          <Alert className="mt-3" variant={result.success ? 'default' : 'destructive'}>
            <Codicon name={result.success ? 'check' : 'error'} />
            <AlertTitle>{result.success ? '审批会话已创建' : '审批创建失败'}</AlertTitle>
            <AlertDescription>
              {result.success ? '请在独立会话审核；通过后执行链路只发送一次并回读验证。' : result.error || '请稍后重试'}
            </AlertDescription>
          </Alert>
        )}
      </div>
    </section>
  )
}
